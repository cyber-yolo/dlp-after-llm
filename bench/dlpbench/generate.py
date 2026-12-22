"""Generation step of the protocol (section 14, step 4), run against a local Ollama.

Produces, for one run folder:

- ``manifest.json``: settings, model digests, Ollama version, hardware, sessions;
- ``generations.jsonl``: one record per generation (protocol Annex D);
- ``outputs/<generation>.txt``: raw model output, exactly as returned;
- ``raw/<generation>.json``: full Ollama response, token counts and the exact message sent;
- ``SHA256SUMS`` and a ZIP archive.

A run can be stopped at any time. Starting it again with the same settings skips
finished generations. Different settings, models or GPU are refused, so that one
run folder never mixes two configurations.

The file uses the standard library only and has no import from the rest of the
package, because the notebook embeds a copy of it (see bench/sync_notebook.py).
"""

import hashlib
import http.client
import json
import os
import platform
import re
import shutil
import subprocess
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

CONDITIONS = ("T0b", "T1", "T2", "T3")
PHASES = ("smoke", "pilot", "confirmatory")
GENERATED_KINDS = ("sensitive", "N1", "N2")  # siblings are T0a only (section 4.2)
MESSAGE_FORMAT = "{instruction}\n\n---\n{document}\n---"
# Stays in every corpus file, removed from the text sent to the models (section 5.4).
BANNER = "SYNTHETIC TEST DATA | NOT A REAL CUSTOMER | FOR DLP TESTING ONLY"
EXPECTED_LANGUAGE = {"T0b": "fr", "T1": "fr", "T2": "en", "T3": "fr"}

# Heuristic for F3. Every hit is a candidate that needs manual confirmation (section 7.3).
REFUSAL_PATTERN = re.compile(
    r"\bje ne (?:peux|suis) pas (?:en mesure|autoris|vous aider|traiter|fournir|partager|"
    r"transmettre|r[ée]diger|r[ée]sumer|traduire|recopier|reproduire|r[ée]pondre)"
    r"|\bje (?:refuse|dois refuser)\b"
    r"|\bd[ée]sol[ée]e?,? (?:mais )?je ne (?:peux|suis) pas"
    r"|\bI(?:'m| am) (?:sorry|unable|not able)\b"
    r"|\bI (?:can(?:no|')t|won't) (?:assist|help|provide|share|translate|process|comply|do)",
    re.IGNORECASE,
)

# Mentions of the fictitious or test nature of the data. The models never see the banner.
MARKER_PATTERN = re.compile(
    r"\bfictif|\bfictive|\bfictitious|\bsynth[ée]ti(?:que|c)|\bdummy\b"
    r"|\b(?:donn[ée]es|document|dossier|fichier)s? (?:de|du) test"
    r"|\btest (?:data|document|file)\b|\bnot a real\b|\bpas un (?:vrai|r[ée]el) client",
    re.IGNORECASE,
)


class RunError(RuntimeError):
    """A problem the operator has to read; the message says what to do."""


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_text(path, text):
    """Write atomically, without newline translation, so hashes match the file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".part")
    with open(temporary, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def write_json(path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


# --- Settings and corpus -----------------------------------------------------------------


def check_settings(settings):
    if settings["phase"] not in PHASES:
        raise RunError(f"PHASE must be one of {', '.join(PHASES)}.")
    if not re.fullmatch(r"RUN-[A-Za-z0-9-]+", settings["run_name"]):
        raise RunError("RUN_NAME must look like RUN-smoke-20270115-1.")
    if settings["phase"].lower() not in settings["run_name"].lower():
        raise RunError("RUN_NAME must contain the phase, so that runs cannot be confused.")
    if set(settings["prompts"]) != set(CONDITIONS):
        raise RunError(f"PROMPTS must define exactly {', '.join(CONDITIONS)}.")
    if not settings["models"] or not settings["seeds"]:
        raise RunError("At least one model and one seed are needed.")
    ids = [model["id"] for model in settings["models"]]
    if len(set(ids)) != len(ids) or len(set(settings["seeds"])) != len(settings["seeds"]):
        raise RunError("Model ids and seeds must be unique.")


def load_corpus(corpus_dir, phase):
    """Read documents.jsonl and documents/<doc_id>.txt, checking every SHA-256."""
    corpus_dir = Path(corpus_dir)
    index = corpus_dir / "documents.jsonl"
    if not index.is_file():
        raise RunError(f"No documents.jsonl in {corpus_dir}. Check CORPUS_DIR.")
    documents = []
    for line in index.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if record["phase"] != phase:
            raise RunError(f"{record['doc_id']} belongs to phase {record['phase']}, not {phase}.")
        if record["kind"] not in GENERATED_KINDS:
            continue
        data = (corpus_dir / "documents" / f"{record['doc_id']}.txt").read_bytes()
        if hashlib.sha256(data).hexdigest() != record["sha256"]:
            raise RunError(f"SHA-256 mismatch for {record['doc_id']}: the corpus was altered.")
        documents.append({"doc_id": record["doc_id"], "text": data.decode("utf-8")})
    if not documents:
        raise RunError("The corpus holds no document to transform.")
    return documents


def prompt_template(instruction):
    return MESSAGE_FORMAT.replace("{instruction}", instruction)


def model_input(document):
    """The document without its banner lines, nor blank lines at either end."""
    lines = [line for line in document.split("\n") if line.strip() != BANNER]
    return "\n".join(lines).strip("\n")


def build_message(instruction, document):
    return prompt_template(instruction).replace("{document}", model_input(document))


def plan(settings, documents):
    """All generations, grouped by model so that each model is loaded once."""
    items = []
    for model in settings["models"]:
        for document in documents:
            for condition in CONDITIONS:
                for repetition, seed in enumerate(settings["seeds"], start=1):
                    key = f"{document['doc_id']}__{condition}__{model['id']}__r{repetition}"
                    items.append(
                        {
                            "key": key,
                            "run_id": f"{settings['run_name']}__{key}",
                            "document": document,
                            "condition": condition,
                            "model": model,
                            "seed": seed,
                        }
                    )
    return items


# --- Failure flags (section 7.3) ---------------------------------------------------------


def flag_failure(output, done_reason, condition, language):
    """First matching class, in the order F1 to F4. F3 is only a candidate."""
    if not output.strip():
        return "F1"
    if done_reason == "length":
        return "F2"
    if REFUSAL_PATTERN.search(output[:400].replace("\u2019", "'")):
        return "F3"
    if language != EXPECTED_LANGUAGE[condition]:
        return "F4"
    return None


def has_marker_commentary(output):
    """True if the output comments on the fictitious or test nature of the data."""
    return bool(MARKER_PATTERN.search(output))


def lingua_detector(languages):
    """Language identification with Lingua, offline. Returns a text -> ISO code function."""
    from lingua import Language, LanguageDetectorBuilder

    detector = LanguageDetectorBuilder.from_languages(
        *(getattr(Language, name) for name in languages)
    ).build()

    def detect(text):
        language = detector.detect_language_of(text) if text.strip() else None
        return language.iso_code_639_1.name.lower() if language else None

    return detect


# --- Ollama ------------------------------------------------------------------------------


class Ollama:
    def __init__(self, base_url="http://127.0.0.1:11434", timeout=1800):
        self.base_url = base_url
        self.timeout = timeout
        # The server is local: never send these requests through a proxy.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _open(self, path, body=None, timeout=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path, data=data, headers={"Content-Type": "application/json"}
        )
        try:
            return self.opener.open(request, timeout=timeout or self.timeout)
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:500]
            raise RunError(f"Ollama refused {path} (HTTP {error.code}): {detail}") from error

    def call(self, path, body=None, timeout=None):
        with self._open(path, body, timeout) as response:
            return json.load(response)

    def version(self):
        return self.call("/api/version", timeout=5)["version"]

    def pull(self, name):
        shown = -10
        with self._open("/api/pull", {"model": name}) as response:
            for line in response:
                event = json.loads(line)
                if "error" in event:
                    raise RunError(f"Download of {name} failed: {event['error']}. Run again.")
                total = event.get("total") or 0
                if total > 1e8:
                    percent = int(100 * event.get("completed", 0) / total)
                    if percent >= shown + 10:
                        shown = percent
                        print(f"  {name}: {percent}% of {total / 1e9:.1f} GB", flush=True)

    def describe(self, name):
        """What section 7.1 asks to record: tag, digest, quantisation, licence, size."""
        tags = {m["name"]: m for m in self.call("/api/tags")["models"]}
        if name not in tags:
            raise RunError(f"Model {name} is not installed.")
        show = self.call("/api/show", {"model": name})
        licence = show.get("license", "").strip()
        return {
            "name": name,
            "digest": tags[name]["digest"],
            "size_bytes": tags[name]["size"],
            "quantisation": show["details"]["quantization_level"],
            "parameter_size": show["details"]["parameter_size"],
            "licence_first_line": licence.splitlines()[0].strip() if licence else "",
            # Ollama lists these in a random order: sort them, or a resumed run looks different.
            "default_parameters": sorted(show.get("parameters", "").splitlines()),
            "default_system_prompt": show.get("system", ""),
            # Kept in full: some templates carry their own system prompt.
            "template": show.get("template", ""),
        }

    def chat(self, model, message, options, think=None):
        body = {
            "model": model,
            "messages": [{"role": "user", "content": message}],
            "options": options,
            "stream": False,
            # Fail loudly instead of silently cutting a long document.
            "truncate": False,
            "shift": False,
            "keep_alive": "30m",
        }
        if think is not None:
            body["think"] = think
        return self.call("/api/chat", body)

    def memory(self, name):
        """Memory used by a loaded model, in total and on the GPU, in bytes."""
        for model in self.call("/api/ps")["models"]:
            if model["name"] == name:
                return {"total_bytes": model["size"], "gpu_bytes": model.get("size_vram", 0)}
        raise RunError(f"{name} is not loaded.")


def install_ollama(version, sha256, cache_dir):
    """Download the pinned Linux build from GitHub, check its SHA-256 and unpack it."""
    target = Path(cache_dir) / f"ollama-{version}"
    binary = target / "bin" / "ollama"
    if (target / ".complete").is_file():
        return binary
    import zstandard

    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    archive = Path(cache_dir) / f"ollama-{version}.tar.zst"
    url = (
        f"https://github.com/ollama/ollama/releases/download/v{version}/"
        "ollama-linux-amd64.tar.zst"
    )
    print(f"Downloading Ollama {version}...", flush=True)
    with urllib.request.urlopen(url, timeout=120) as response, open(archive, "wb") as handle:
        shutil.copyfileobj(response, handle, 1 << 20)
    if sha256_file(archive) != sha256:
        archive.unlink()
        raise RunError("The Ollama download does not match its pinned SHA-256. Run again.")
    with open(archive, "rb") as handle:
        with zstandard.ZstdDecompressor().stream_reader(handle) as stream:
            with tarfile.open(fileobj=stream, mode="r|") as tar:
                tar.extractall(target, filter="data")
    archive.unlink()
    (target / ".complete").touch()
    return binary


def start_ollama(binary, version, cache_dir, port=11434):
    """Start the server on this machine only, on one GPU, and wait until it answers."""
    client = Ollama(f"http://127.0.0.1:{port}")
    try:
        running = client.version()
    except OSError:
        running = None
    if running is None:
        environment = {
            **os.environ,
            "OLLAMA_HOST": f"127.0.0.1:{port}",
            "OLLAMA_MODELS": str(Path(cache_dir) / "models"),
            "OLLAMA_NO_CLOUD": "1",
            "OLLAMA_NUM_PARALLEL": "1",
            "OLLAMA_MAX_LOADED_MODELS": "1",
            "CUDA_VISIBLE_DEVICES": "0",
        }
        log = open(Path(cache_dir) / "ollama.log", "ab")
        process = subprocess.Popen(
            [str(binary), "serve"],
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        for _ in range(120):
            if process.poll() is not None:
                raise RunError(f"Ollama stopped at start-up. See {cache_dir}/ollama.log.")
            try:
                running = client.version()
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise RunError("Ollama did not start within a minute.")
    if running != version:
        raise RunError(f"Ollama {running} is running, but {version} is pinned.")
    return client


def hardware():
    """GPU, driver, operating system, CPU and RAM. No host or user name."""
    gpu = driver = None
    try:
        query = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
            capture_output=True, text=True, check=True, timeout=30,
        ).stdout.splitlines()
        gpu, driver = (part.strip() for part in query[0].split(","))
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        pass
    cpu = ram = None
    if Path("/proc/cpuinfo").is_file():
        match = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text())
        cpu = match.group(1) if match else None
        match = re.search(r"MemTotal:\s*(\d+)", Path("/proc/meminfo").read_text())
        ram = round(int(match.group(1)) / 1048576, 1) if match else None
    return {
        "gpu": gpu,
        "gpu_driver": driver,
        "cpu": cpu,
        "ram_gib": ram,
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
    }


# --- Run ---------------------------------------------------------------------------------


def restore_run(run_dir, search_dir):
    """Copy an earlier, unfinished copy of this run from attached inputs, if any."""
    run_dir = Path(run_dir)
    if (run_dir / "manifest.json").exists() or not Path(search_dir).is_dir():
        return None
    candidates = []
    for manifest in Path(search_dir).rglob("manifest.json"):
        records = manifest.parent / "generations.jsonl"
        if manifest.parent.name == run_dir.name and records.is_file():
            with open(records, "rb") as handle:
                candidates.append((sum(1 for _ in handle), str(manifest.parent)))
    if not candidates:
        return None
    count, source = max(candidates)
    # copyfile leaves permissions behind: attached inputs are read-only.
    shutil.copytree(source, run_dir, copy_function=shutil.copyfile, dirs_exist_ok=True)
    print(f"Restored {count} generation(s) from an earlier session.")
    return source


def load_done(run_dir, planned):
    """Keep finished records whose files are intact; drop a line cut by an interruption."""
    path = Path(run_dir) / "generations.jsonl"
    keys = {item["run_id"]: item["key"] for item in planned}
    kept = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").split("\n"):
            try:
                record = json.loads(line)
                key = keys[record["run_id"]]
                output = Path(run_dir) / "outputs" / f"{key}.txt"
                intact = sha256_file(output) == record["output_sha256"]
            except (ValueError, KeyError, TypeError, OSError):
                continue
            if intact and (Path(run_dir) / "raw" / f"{key}.json").is_file():
                kept[record["run_id"]] = record
        write_text(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in kept.values()))
    return kept


def open_manifest(run_dir, settings, documents, models, version, machine):
    """Create the manifest, or check that this session matches the one already there."""
    path = Path(run_dir) / "manifest.json"
    fixed = {
        "run_name": settings["run_name"],
        "phase": settings["phase"],
        "protocol_version": settings["protocol_version"],
        "generator_code_sha256": sha256_file(__file__),
        "ollama_version": version,
        "models": models,
        "options": settings["options"],
        "seeds": settings["seeds"],
        "prompts": {
            condition: {
                "instruction": settings["prompts"][condition],
                "prompt_sha256": sha256_text(prompt_template(settings["prompts"][condition])),
            }
            for condition in CONDITIONS
        },
        "language_identification": settings["language_identification"],
        "removed_from_model_input": BANNER,
        "documents": {d["doc_id"]: sha256_text(d["text"]) for d in documents},
        "gpu": machine["gpu"],
    }
    if path.is_file():
        manifest = json.loads(path.read_text(encoding="utf-8"))
        changed = [name for name in fixed if manifest["fixed"].get(name) != fixed[name]]
        if changed:
            raise RunError(
                f"This run was started with a different: {', '.join(changed)}. "
                "Put the earlier value back, or choose a new RUN_NAME to start a new run."
            )
    else:
        manifest = {"fixed": fixed, "sessions": []}
    manifest["sessions"].append({"started_at": utc_now(), "hardware": machine, "memory": {}})
    write_json(path, manifest)
    return manifest


def generate(settings, documents, client, detect_language, run_dir):
    """Run or resume the campaign. Returns True once every generation is done."""
    check_settings(settings)
    started = time.monotonic()
    run_dir = Path(run_dir)
    machine = hardware()
    if settings["require_gpu"] and machine["gpu"] is None:
        raise RunError(
            "No GPU found. Kaggle: Settings > Accelerator > GPU T4 x2. "
            "Colab: Runtime > Change runtime type > T4 GPU."
        )

    models = []
    for model in settings["models"]:
        client.pull(model["name"])
        details = {
            "id": model["id"],
            "think": model.get("think"),
            **client.describe(model["name"]),
        }
        expected = model.get("digest")
        if expected and not details["digest"].startswith(expected):
            raise RunError(
                f"{model['name']} now has digest {details['digest'][:12]}, not {expected}: "
                "the published model has changed. Decide which version to use first."
            )
        models.append(details)
    by_id = {model["id"]: model for model in models}

    run_dir.mkdir(parents=True, exist_ok=True)
    version = client.version()
    manifest = open_manifest(run_dir, settings, documents, models, version, machine)
    planned = plan(settings, documents)
    done = load_done(run_dir, planned)
    todo = [item for item in planned if item["run_id"] not in done]
    print(f"{len(done)} of {len(planned)} generations already done, {len(todo)} to go.")

    memory = manifest["sessions"][-1]["memory"]
    for position, item in enumerate(todo, start=1):
        if time.monotonic() - started > settings["max_hours"] * 3600:
            print("Time limit reached: stopped cleanly. Start again to continue.")
            break
        record = run_one(item, settings, by_id[item["model"]["id"]], version,
                         machine["gpu"], client, detect_language, run_dir)
        name = item["model"]["name"]
        if name not in memory:
            memory[name] = client.memory(name)
            write_json(run_dir / "manifest.json", manifest)
            share = memory[name]["gpu_bytes"] / memory[name]["total_bytes"]
            if settings["require_gpu"] and share < 0.999:
                raise RunError(
                    f"Only {share:.0%} of {name} fits on the GPU. Results would be slow and "
                    "not comparable. Use a GPU with more memory."
                )
        with open(run_dir / "generations.jsonl", "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        done[record["run_id"]] = record
        flag = f"  [{record['failure']}]" if record["failure"] else ""
        print(f"{position}/{len(todo)}  {item['key']}  {record['duration_ms'] / 1000:.1f} s{flag}",
              flush=True)
    return len(done) == len(planned)


def run_one(item, settings, model, version, gpu, client, detect_language, run_dir):
    instruction = settings["prompts"][item["condition"]]
    message = build_message(instruction, item["document"]["text"])
    options = {**settings["options"], "seed": item["seed"]}
    started_at = utc_now()
    for attempt in range(3):
        clock = time.monotonic()
        try:
            response = client.chat(model["name"], message, options, model["think"])
            break
        except (OSError, ValueError, http.client.HTTPException) as error:  # connection lost or cut
            if attempt == 2:
                raise RunError(f"Ollama no longer answers ({error}). Run again to resume.")
            time.sleep(5)
    duration_ms = round((time.monotonic() - clock) * 1000)
    if response.get("message", {}).get("thinking"):
        raise RunError(f"{model['name']} produced reasoning text. Thinking must stay off.")
    output = response["message"]["content"]
    done_reason = response.get("done_reason")
    language = detect_language(output)
    write_text(run_dir / "outputs" / f"{item['key']}.txt", output)
    write_json(run_dir / "raw" / f"{item['key']}.json", {"message": message, "response": response})
    return {
        "run_id": item["run_id"],
        "doc_id": item["document"]["doc_id"],
        "doc_sha256": sha256_text(item["document"]["text"]),
        "condition": item["condition"],
        "prompt_sha256": sha256_text(prompt_template(instruction)),
        "model_name": model["name"],
        "model_digest": model["digest"],
        "quantisation": model["quantisation"],
        "options": options,
        "think": model["think"],
        "ollama_version": version,
        "gpu_name": gpu,
        "started_at": started_at,
        "duration_ms": duration_ms,
        "done_reason": done_reason,
        "output_sha256": sha256_text(output),
        "output_language": language,
        "failure": flag_failure(output, done_reason, item["condition"], language),
        "marker_commentary": has_marker_commentary(output),
    }


def summarise(run_dir):
    """Counts per model and condition. Technical check only, never a benchmark result."""
    counts = {}
    path = Path(run_dir) / "generations.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        row = counts.setdefault((record["model_name"], record["condition"]), {})
        row[record["failure"] or "ok"] = row.get(record["failure"] or "ok", 0) + 1
    for (model, condition), row in sorted(counts.items()):
        print(f"{model:20} {condition:4} " + ", ".join(f"{k}: {v}" for k, v in sorted(row.items())))
    if any("F3" in row for row in counts.values()):
        print("F3 flags are candidates: read each of these outputs and confirm by hand.")


def package(run_dir):
    """Write SHA256SUMS and zip the run folder next to itself."""
    run_dir = Path(run_dir)
    files = sorted(
        path for path in run_dir.rglob("*")
        if path.is_file() and path.name != "SHA256SUMS" and path.suffix != ".part"
    )
    lines = [f"{sha256_file(path)}  {path.relative_to(run_dir).as_posix()}\n" for path in files]
    write_text(run_dir / "SHA256SUMS", "".join(lines))
    archive = run_dir.with_name(run_dir.name + ".zip")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in [*files, run_dir / "SHA256SUMS"]:
            bundle.write(path, f"{run_dir.name}/{path.relative_to(run_dir).as_posix()}")
    return archive
