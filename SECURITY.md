# Security

## Authority and file access

KSE runs native code in the Kodi process. Kodi and the selected app are trusted participants. Other code running as the same account, including another native Kodi add-on, can access the account's resources and process. KSE's ownership checks prevent accidental or cross-user access on a private local profile. They do not provide an intra-process sandbox.

The engine uses Kodi's active add-on profile. It accepts only `sessions/<32 hex characters>/scene.kse` within that profile. Linux uses directory descriptors and `openat`, checks user ownership, private session modes, regular files and link counts, and refuses symlinks. Python holds an exclusive profile lease and an exact per-session launcher lease. The engine claims an exclusive session file once for that invocation and checks the launcher lease while frames run. A cancelled client releases its lease. The engine closes on the next resumed frame if the owner is gone, or after six seconds of active callbacks without an accepted command. A pause in Kodi's game menu does not consume the whole idle budget.

Python cleans up known files belonging to its session after the engine stops. A fresh owner may remove known stale files only after it can acquire the old engine lease. An unexpected file or still-active prior session causes a refusal. Session writes use same-directory temporary files and atomic rename. Recovering from process interruption is done by reopening a new session. The protocol has no requirement to preserve volatile commands across machine power loss.

## Data and execution limits

- Wire framing is ASCII `KSE1` with a monotonic request sequence, a single outstanding batch, at most 4 KiB and 32 commands, a 10 Hz native polling ceiling, and 16 retained selection events. A version mismatch, replay, invalid object, nonfinite value or oversized batch is rejected. Staging and validation precede application. CPU and GPU data for a failed replacement preserve the previous scene.
- Native accepts glTF 2.0 scene bytes up to 4 MiB, up to 16 mesh nodes and 128 accessors or views, 32,768 vertices, 98,304 indices and a 24 MiB cumulative parse allocation budget. Static meshes have one primitive each. Materials use embedded 2 MiB PNG or JPEG payloads, decoder dimensions up to 1024², and up to 4,194,304 decoded texture pixels per scene. Pending assets are bounded to 16 scene slots and 16 image slots per session.
- glTF is parsed from memory. The parser's external-file loader is unused. Mesh resources are embedded or carried by a GLB BIN chunk. Session commands carry object names and numeric slots, and select from fixed operations. Rendering does not execute arbitrary shaders from app assets, shell commands or code.
- Gallery reads movie entries using in-process Kodi JSON-RPC. Only local artwork references go through Kodi's image VFS. Raw artwork bytes bounded by the SDK are passed to the engine. The engine receives no library paths, credentials or filesystem locations from messages. No KSE runtime listener, service, remote render process, analytics or external inference is used.
- App diagnostic messages, native selection tags and camera events are emitted at Kodi's debug level. The filename and title from a library entry are kept out of KSE's diagnostics.
- The optional pose record is bounded within the existing state response. Pose carries world coordinates, validated orientation, scene generation and frame number, and is published at up to 10 Hz on change. The SDK checks finite values and ordering, and binds the data to its existing session lease.

## Explicit scene acquisition

Each Program can use one packaged, pinned HTTPS manifest. The prompt shows its source, license and expected size before requesting consent. A private valid cache is checked first and opens without network access. The downloader accepts one self-contained glTF file up to 4 MiB, bounds transfer time, verifies its byte count, digest and container/resource constraints, and uses a private atomic cache replacement. The native parser independently enforces mesh, accessor, image and allocation budgets on launch. Redirects, ambient proxies, additional downloads, archive payloads and remote assets are excluded. The authorized URL is chosen during packaging. The workspace's default artifacts have an unconfigured origin, and the qualification origin is loopback inside the disposable test sandbox.

## Qualification

[Native and Python defensive tests](QUALIFICATION.md) cover malformed assets, lease ownership, replay, staged operations, atomic rejection and ordinary lifecycle. The private campaign uses a small input subset and a reviewable decoder surface. Independent review findings and remaining hardware, parser and context-loss coverage are tracked in [the security report](QUALIFICATION.md). Direct unpublished security reports to the campaign coordinator.
