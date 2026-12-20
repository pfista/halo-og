# Native Metal performance checks

Keep the original assets and 30 Hz gameplay simulation. Compare rendering work
at an explicit resolution, with the same interpolation, frame cap, VSync and
anti-aliasing settings. A fullscreen ANGLE run renders its original logical
picture and upscales it; its drawable size is not an equal native-resolution
workload.

The packet builder initializes only alignment and trailing padding before
copying a payload. It owns an immediate copy of transient guest geometry and
preserves every wire byte, bound and rejection.

The host retains one shared draw-input buffer up to 16 MiB, matching the guest's
normal soft batch size. It copies guest bytes directly into that storage once
under the host mutex, after the prior submission has completed. An immutable
view carries the current packet extent through validation and execution; no
zero-filled intermediate vector or second full packet copy is needed. Larger valid
packets use temporary exact-size buffers. Command-local payload bounds still
reject offsets into unused retained capacity. Shutdown releases the buffer.

Pipeline entries cache immutable shader binding requirements and texture masks.
Each public prepare/encode call still validates the current geometry, textures,
samplers and border companions. Encoding uses the pipeline and depth state from
that validation without looking them up again. Draw order, state rebinding,
blended pass boundaries, shader compiler flags and synchronous completion are
unchanged in the reference path.

Native Metal decodes compact vertex input on the GPU by default. To compare with
the CPU input path, set this in the local configuration and restart:

```ini
[debug]
metal_gpu_vertex_decode = false
```

The default is `true`. Eligible draws snapshot their original compact streams
into owned packet storage, and the vertex shader decodes the input registers.
The original NV2A instruction translation then runs unchanged. Immediate draws
and draws whose compact payload would be larger retain CPU expansion. There is
no environment-variable override. With `gpu_stats = true`, `Native vertex input` records the
selected draw counts and compact/uploaded/reference vertex bytes per frame.

The native host reuses a render pass for consecutive draws with blending
disabled or ONE/ZERO/ADD replacement blending, no visibility query, and the
same color and depth/stencil attachments.
The reference path rebinds every original draw state. Resource operations, clears, copies,
queries, presentation, attachment changes and packet completion end the pass.
Destination-dependent blended draws preserve their original per-draw store
boundary: the broader reuse experiment changed captured color bytes and was
rejected. Replacement blending writes each enabled RGB/alpha channel without
reading its previous value; masked channels retain their earlier writer. A
following destination-dependent draw first stores that replacement run.
Atomic packet validation remains in place.

Packet preparation retains an immutable draw snapshot with its validated
pipeline and depth/stencil state. Encoding reuses that preparation while still
checking command-buffer/device validity and geometry-upload ordering. Direct
mutable draw callers retain full validation. Packet bytes and resources remain
owned through GPU completion.

A full clear may start the next compatible destination-independent draw pass.
Only uniform-definition metadata may intervene; cleared attachments must match
the draw's objects and footprint. Queries, destination-dependent blending,
partial or channel-masked clears and other resource operations retain separate
clear passes. Uncleared color/depth/stencil aspects retain LOAD/STORE semantics.

Geometry, texture, uniform and encoder binding reuse are enabled by default. Asynchronous
submission remains opt-in. These local configuration values are the defaults:

```ini
[debug]
metal_geometry_cache = true
metal_cache_bindings = true
metal_texture_cache = true
metal_uniform_cache = true
metal_async_submit = false
```

Restart after changing them. Geometry reuse requires GPU vertex decoding and
compares active source bytes, declaration metadata, fixed attributes and original
indices on every draw, including repeated draws after a same-frame memory edit.
The CPU shadow and GPU caches each retain at most 2,048 entries and 64 MiB.
Upload and packet-preparation storage temporarily adds to those limits.
The first use retains a CPU snapshot and sends ordinary compact input; a second
byte-identical use promotes it to owned private GPU buffers. Continuously changing
geometry therefore avoids repeated private-buffer allocation. Set
`metal_geometry_cache` and `metal_cache_bindings` to `false` to compare those
paths. No environment overrides exist.
Binding reuse skips setters only when state and resource bindings match within
the same live encoder; every pass boundary invalidates them.

Texture lookup uses bounded resource indices, exact metadata keys and cached
layout plans. Render-target memo entries include the current backing dimensions.
Alias ordering, memory-generation checks and full palette hashes still run;
changing texture bytes or a palette within a frame remains visible.

Uniform reuse shares only byte-identical vertex or pixel constant blocks within
one owned packet. A hash selects candidates; a full byte comparison decides
reuse, preserving signed zero and original register bits. Typed definitions
precede their draws, and a complete definition/draw group is reserved before
emission. Flushes reset the bounded dictionary, so references cannot cross
packets. Legacy command-local uniform bounds remain strict. Either new cache
can be disabled independently for comparison after a restart.

Asynchronous submission requires interpolation at startup. It retains at most
four packets with shared input buffers up to 16 MiB each, while preserving a
separate limit of two queued presentations. Admission also holds the next query
prefix once that presentation budget is full. Larger valid packets use owned
temporary buffers within the same packet budget. Lens-flare queries submit their completed query group
before the remaining frame drawing. Visibility reads wait through that query's
END submission and return its exact current result; later incomplete drawing may
continue. Attachment readbacks, callbacks, settings, explicit fences and exit
still drain all accepted work. Turning interpolation off live fences each Present
before updating original flip timing. Keep this option off until presentation and
input latency have been assessed separately from throughput.

With GPU statistics enabled, the submission mode and per-sequence GPU completion
records distinguish accepted CPU frames from completed GPU work. Async Native
timing and the on-screen counter track CPU submissions; GPU-end intervals measure
renderer throughput, not physical presentation or input latency. The benchmark
requires complete Present completion coverage before reporting async throughput.
The copy stage includes acquiring storage; async waits for a reusable slot also
appear in completion-wait timing, so it does not isolate memcpy cost.

## Repeatable game measurements

`tools/macos_renderer_benchmark.py` freezes a selected host/guest pair and its
bundled dependencies into a fresh output directory. It uses isolated offline
settings and saves, original stock maps, scripted camera input, no screenshots
and no Metal API validation. Diagnostic logging is included in the timings.
It verifies map/player readiness, the actual foreground game PID, requested
settings and a clean game exit. Native sampling excludes the first 150 gameplay
ticks. ANGLE excludes startup and five seconds after player readiness.

New renderer benchmarks, Mac benchmark/multiplayer/map-collection checks and Metal playtest
profiles enable the original on-screen FPS counter with `display_framerate true`
in their isolated `init.txt`. Display runtime and native benchmark runs inherit
the profile startup script. The counter appears at the bottom right and averages
rendered frames over half a second; it is separate from the 30 Hz gameplay tick.
Use the same command for any ad-hoc visible game test. Existing frozen evidence
and pixel-comparison fixtures retain their recorded startup scripts. Earlier
performance measurements below did not include this counter; new measurements
include its small HUD rendering cost.

```sh
python3 tools/macos_renderer_benchmark.py \
  --assets /path/to/original/assets \
  --host /path/to/halo-metal --guest /path/to/halo_guest.elf \
  --renderer metal --level chillout \
  --output build/performance/chillout-attempt1 \
  --seconds 40 --render-height 0 --fps-limit 0 \
  --vsync off --anti-aliasing fxaa
```

Use `--level b30` for Silent Cartographer. For ANGLE select its matching host and
guest and `--renderer angle`. Each run needs a fresh output directory. The Mac
must be unlocked and the game must stay in front; run measurements sequentially
without concurrent builds or GPU tests. Camera input follows elapsed time, so
loading and spawn timing can shift its phase. Compare draw and submission counts
alongside frame timings and repeat runs before generalizing gains.

For motion comparisons, `--interpolation off --fps-limit 30` requests the
original rendering reference. Native Metal's `--interpolation on --fps-limit 60`
requests smooth rendering with a 60 FPS cap. ANGLE ignores the native-only cap;
with interpolation enabled it uses its existing VSync/display pacing. These
setting comparisons do not establish image or cinematic motion parity.

The output binds binary/map hashes, exact configuration, environment override
names, activation observations and logs. Native results report completed-present
intervals, observed simulation Hz, physical/logical target sizes and host phase
totals. GPU duration overlaps completion wait; do not add them together. The
optional `render-passes` metric counts original-draw passes, excluding separate
clear, filter and presentation passes.

### Private benchmark launcher identity

Earlier frozen app copies retained the normal app's bundle identifier and
`CFBundleExecutable=halo` while a benchmark directly launched `halo-metal`.
Cocoa activation could open the copied primary executable, creating an extra
Halo instance and moving foreground ownership away from the measured PID.
Affected runs cannot establish gameplay performance.

Each frozen pair now uses a private `Halo Renderer Benchmark.app` with a unique
bundle identifier and `CFBundleExecutable` set to the selected host's exact
filename. It contains only that selected executable and registers no URL
handlers. Packaged Frameworks and Resources retain their relative paths; raw
hosts retain their existing external library paths. Host and guest bytes remain
identical to their selected sources, with no resigning or claim that the private
wrapper preserves the original whole-app signature. Existing data/save
environment overrides also bind OS relaunches to the isolated run directory.
CPU tests check the private identity, executable metadata, omitted URL handlers,
relative dependencies and unchanged binary hashes.

The optional `--interpolation on|off` argument uses the existing Smooth Motion
setting, defaulting to on. Native frame caps apply only to native Metal. ANGLE
with interpolation off retains original 30 FPS pacing; ANGLE with it on uses
its existing VSync pacing rather than the native cap.

## Rendering checks

`tools/test_metal_render_pass_reuse.py` compares intermediate color, depth,
stencil and query bytes between isolated and reused passes with Metal API
validation enabled. It covers attachment and command-buffer changes, copy/clear
boundaries, rejection cleanup and fractional blended UNorm results. The BGRA8
replacement cases cover overlapping/disjoint scissors, RGB/alpha write masks,
depth/stencil pass and failure operations, and the store before fractional
additive blending.

The production ILP32 ordered-frame replay retains all 378 recorded checkpoints;
the coalesced replay checks six final outputs from 126 original draws in one
submission. Both are needed: per-draw readbacks alone prevent reuse and would
miss a difference introduced by combining draws. These captured-frame proofs
do not establish all-scene retail parity or achieved gameplay FPS.

## October 5 performance pass

The blend-disabled-only implementation preserves all 378 ordered checkpoints
and all six coalesced final outputs with API validation enabled. The focused
GPU fixture produces 13,608 identical checkpoint bytes with 32 isolated draw
passes versus 25 reused passes. All 80 targeted CPU tests and 103 production
FXAA readbacks also pass.

A warmed headless A/B/B/A comparison uses the same ILP32 guest, the same 126
recorded draws at 640x480, and fresh original target seed uploads before every
iteration. Five warmups precede 30 measured iterations in each of four runs.
The pooled median host cost is 5.386 ms before and 4.006 ms after, a 25.6%
reduction across 60 samples per variant. All six final attachment/query outputs
match exactly in all four runs. Individual medians are 5.810, 4.047, 3.939 and
4.593 ms; baseline drift limits the precision of the pooled percentage.

This measures host packet copy, preflight, encoding and GPU completion. It
excludes live gameplay packet building and presentation, uses the captured
resolution, and does not establish native-resolution gameplay FPS. Evidence:
`build/metal-poc/performance-pass-headless-timing-attempt1/result.json`, SHA256
`1bc96661d97908313c980092f2255af98c65911221ccacf8424ff7da1490eeb6`.

The reported 15–30 FPS cases are multiplayer Chill Out and campaign Silent
Cartographer. A baseline Chill Out camera run at 3600x2338, interpolation on,
uncapped, VSync off and FXAA averaged 116.37 FPS with 30.007 simulation Hz. This
path did not reproduce the reported drops. Its original harness record remains
failed because a focus check raced the natural timer exit; separate recollected
timing/exit evidence retains that limitation rather than rewriting the result.
The harness now checks process exit after a foreground observation. Earlier
locked sessions, launcher identity failures and lost-focus runs remain invalid.

### Completed fullscreen comparison

All ten cases in `build/macos-metal/performance-pass-attempt1/matrix-attempt5/`
passed foreground, configuration, binary and clean-exit checks. Its `matrix.json`
SHA256 is `5ee5bb8bb61f94e81c4eba557da49575c7710551a91fc0527f616c86680b2395`.
Native runs render at 3600x2338 with FXAA, interpolation enabled and no frame cap.
Both native variants use the same new guest, so these pairs measure host pass
reuse rather than isolating the guest payload-copy change.

| Stationary scene | VSync | Original host FPS | Pass-reuse host FPS | Original / reuse p95 ms |
| --- | --- | ---: | ---: | ---: |
| Silent Cartographer opening | Off | 35.59 | 38.98 | 44.80 / 40.49 |
| Silent Cartographer opening | On | 34.48 | 39.03 | 49.65 / 40.26 |
| Chill Out, offline solo | Off | 147.32 | 153.71 | 10.12 / 9.83 |
| Chill Out, offline solo | On | 118.79 | 118.73 | 9.64 / 9.63 |

The campaign opening reproduces severe slowdown and long stalls; the solo
Chill Out path does not reproduce the reported multiplayer drops. Campaign
frames still reach 182–252 ms, and observed simulation progress averages about
29.2–29.3 Hz despite the unchanged 30 Hz simulation schedule. VSync does not
explain that campaign slowdown. This is one before/after pair per setting;
camera phase, scene activity and thermal drift limit causal/general claims.

ANGLE references average 313.21 FPS in the campaign opening and 463.61 FPS in
solo Chill Out. Their original rendered picture is 738x480, substantially fewer
pixels than native Metal. Those swap measurements do not prove equal-resolution
renderer performance or actual display refresh. Both references also retain
their own shader/asset-loading stalls.

These are 40-second stationary `look:0` runs with audio disabled and diagnostic
logging included. They exclude multiplayer peers, combat, campaign traversal
and input-latency validation. Original map/UI hashes are bound in each record;
the player-readiness check confirms a player, rather than a complete scenario
or all participants. Idle physical controllers are assumed. The private launcher
identity correction is commit `de52b60a`; its 16 focused CPU tests pass.

### Final merged-main validation

The dual renderer build succeeds at
`7ad3151071a23565ae38d41b9de1ddda6519558e` after merging current main. All 95
targeted renderer/transport/benchmark/interpolation CPU checks pass, as do 36
presentation, controller/input, camouflage, Overshield and solo-start
compatibility checks. The installed app passes strict signature verification;
its BuildInfo source and both guest hashes match the build. An initial personal
settings checksum changed during installation, so that comparison is not
reported as unchanged. The subsequent isolated content checks leave the current
personal configuration untouched.

Four 30-second original Silent Cartographer loading checks pass with Metal and
ANGLE, each with Smooth Motion off/on. All use isolated settings/saves and exit
cleanly with original draw activity and no recorded runtime faults. Metal API
validation is observed, including native 3600x2338 storage/drawables and
advancing gameplay ticks. Evidence:
`build/macos-metal/performance-pass-attempt1/final-motion-content-smoke-attempt1/motion-content-smoke.json`,
SHA256 `b1791f4ba8c8e2a42609b9c518e8873f8a26ae6f16bc738c3ba23238b6fb5edb`.
These have no foreground, FPS, visual-motion or image-parity gate. The earlier
foreground motion attempt lost focus and remains failed, with its timings
discarded. The reported Pelican jump still needs a focused visual playtest.

## October 8 allocation and preparation pass

`tools/test_metal_packet_buffer.py` exercises the production host with Metal API
validation enabled: changing packet payloads produce exact expected color bytes;
late-invalid commands leave attachments and submission sequences unchanged;
growth, smaller packets, oversized temporary allocations, command-local bounds
and context reset are checked. The draw-encoder fixture also checks cached
requirements against changed textures/samplers, sparse stage masks, unsupported
shader bindings and cache eviction.

A headless A/B/B/A sequence repeated twice compares frozen pre-change host and
encoder sources with both optimizations. Each run warms five packets, then
measures 100 synchronous submissions of 32 untextured draws to a 4x4 target,
with 512 KiB of extra packet padding. Median-of-run-medians falls from 0.382 ms
to 0.317 ms (17.2%). Warm measured packet-buffer allocations fall from 100 to
zero per run. All eight runs complete and the final expected color bytes match.
Evidence: `build/renderer-pass-20261008/result.json`, with source/binary hashes
and individual run timings. This isolates allocation/preparation overhead on a
controlled workload; it does not establish gameplay FPS or smoother motion.

Two 40-second Silent Cartographer opening runs use the rebuilt native host with
the same existing guest, original assets, isolated settings/saves, stationary
camera, Smooth Motion on, uncapped rendering, VSync off and AA off. Both pass
foreground, settings and clean-exit checks; timing excludes the first 150
gameplay ticks and includes diagnostics and the FPS counter.

| Internal render height | FPS | Median / p95 frame ms | Max frame ms | Observed simulation Hz |
| --- | ---: | ---: | ---: | ---: |
| Native | 42.10 | 21.50 / 36.85 | 163.66 | 29.37 |
| 720p | 52.75 | 16.83 / 30.70 | 170.48 | 29.48 |

These compare resolutions on the updated host, not pre/post gameplay
performance. GPU cost falls from 5.90 to 2.40 ms/frame and completion wait from
8.47 to 4.56 ms/frame, while packet copy remains about 2.35 ms/frame. Each frame
still submits about 5.2--5.3 synchronous packets containing about 19 MB in total
and allocates roughly 20 visibility-result buffers. Both runs have zero warmed
packet-buffer allocations, but long stalls remain; neither establishes steady
60/120 FPS. Evidence is in `campaign-native/benchmark.json` and
`campaign-720p/benchmark.json` under `build/renderer-pass-20261008/`.

The planned follow-up for this allocation pass was a live comparison of original
Chill Out and Silent Cartographer at matching internal resolutions, recording
median/p95 frame intervals, simulation progress, preparation/GPU/completion waits
and allocation counts. Combat, traversal and multiplayer observations are needed
before claiming a general gain. Native resolution can be much more expensive
than 720p/1080p.

At this stage, the next investigation was to attribute campaign waits to the
then-current 4 MiB batch limit, visibility collection,
texture-cache `KickPushBuffer`, profiling callbacks and presentation. Native
visibility collection flushes and waits; changing its availability policy can
change lens-flare timing.

Other optimization candidates are guest geometry scratch allocations,
upload staging buffers and preflight resource-map copies. Asynchronous submits
need separate in-flight ownership, retirement, query/readback and input-latency
validation. Broader blended pass reuse remains rejected by the earlier captured
byte comparison. Keep the 30 Hz simulation and original shader math unchanged.

## Silent Cartographer cutscene stall attribution

The October 8 diagnostic pass records every real guest flush reason and wire
sequence, individual source-library compilations, host packet phase counters,
pipeline creation time and the original cinematic/input flags. Enable the
existing `debug.gpu_stats` / `HALO_GPU_STATS` diagnostics; no new setting is
required. `tools/metal_cutscene_analyze.py LOG --output analysis.json` joins
host and guest packets by sequence and maps guest frame N to completed frame
N+1. Host and guest timestamps have different epochs. GPU time overlaps
completion waiting; shader/pipeline creation is contained in packet preparation.
These attribution counters must not be added as independent frame phases.

Two isolated 40-second 720p captures remain in the cinematic throughout their
initialized frames. A player existing is therefore insufficient evidence that
gameplay has begun. Both preserve original stock assets, Smooth Motion, the
30 Hz simulation, uncapped rendering, VSync off and AA off, with foreground and
clean-exit checks passing. Diagnostics/FPS-counter overhead is included.
Only the native frontend object is rebuilt for these diagnostic guests; all
other guest objects are frozen and reused equally. They are not full builds of
the concurrent dirty checkout. Frozen object and binary manifests are under
`build/metal-cutscene-20261008/`.

The baseline has 15 post-tick-150 present gaps over 50 ms; every one contains
first-use source compilation or pipeline creation. Its cache-warm subset has
no gap over 50 ms (58.93 FPS, p95 29.88 ms, maximum 41.20 ms). One cinematic
frame at tick 845 takes 272.96 ms, including 236.64 ms preparation, 193.68 ms
source compilation and 39.37 ms pipeline creation; GPU execution is 3.26 ms.
An earlier tick-96 frame takes 634.45 ms, including 575.41 ms preparation and
9.05 ms GPU execution. This directly identifies large CPU compiler stalls;
water may contribute to sustained GPU work, but these counters do not isolate
its cost.

### Larger batches and concurrent source compilation

Three further captures run sequentially, with GPU tests/builds stopped. They
compare serial compilation with 4 MiB batches, serial compilation with 16 MiB
batches, and concurrent compilation with the same 16 MiB guest. The serial
host variants differ only in retained packet capacity. All three pass their
foreground/clean-exit checks and sequence joins, and remain cinematic. The
table compares matching simulation ticks 150--1040.

| Variant | Post-tick-150 FPS | p95 frame ms | Warm submits/frame | Warm completion wait ms/frame |
| --- | ---: | ---: | ---: | ---: |
| Serial / 4 MiB | 54.91 | 30.60 | 5.345 | 4.490 |
| Serial / 16 MiB | 58.48 | 27.90 | 1.552 | 3.345 |
| Concurrent / 16 MiB | 58.55 | 28.21 | 1.557 | 3.356 |

The 16 MiB soft limit and matching bounded reusable input buffer reduce small
synchronous submission cycles. The 64 MiB hard limit, explicit visibility,
callback, `KickPushBuffer`, readback, settings, resize and presentation barriers
are retained. Oversized valid packets still receive temporary exact-size
storage; command-local bounds remain independent of retained capacity. These
captures support a scoped batching improvement (about 6.5% average FPS), not a
general gameplay or latency guarantee. Seven production buffer-policy CPU
checks cover growth, exact limits, oversized/fallback allocation and failure;
the updated GPU ownership fixture passes.

Concurrent compilation is bounded to the two missing stages of one program.
Exact source/compiler contracts are preserved; cache hits and single missing
stages use the serial path. Callbacks own only retained request results; both
finish before caller-side function validation and packet-local cache staging.
Publication still waits for complete packet validation. Failure, retry, partial
hit, duplicate, malformed-source and exact-pixel GPU checks pass.

The concurrent capture records 224.02 ms of overlapping source-library
intervals across 14 packets, with at most two requests active. Its first
initialized-frame preparation is 1301.00 ms versus 1454.71 ms for serial
16 MiB; whole-run FPS is effectively unchanged. Source-compile durations can
overlap each other and exceed preparation wall time. Most later misses are
single-stage or pipeline creation, so this does not remove their first-use
hitches: the concurrent capture still has 15 gaps above 50 ms. More complete
prewarming/offline shader work needed separate design and evidence, described
in the later Pelican investigation below.

Evidence: `clean-run-protocol.json`, `clean-comparison.json`, `run-serial-4m-clean-720p/`,
`run-serial-16m-clean-720p/` and `run-async-16m-clean-720p/` under
`build/metal-cutscene-20261008/`. The diagnostics include logging/FPS-counter
overhead, stationary input and a single Mac at 720p. Native-resolution,
combat, multiplayer and visual/retail comparisons remain outside this result.

Water retains independently authored 128/64/32/16 bumpmap levels, original
uniform animation, destination-alpha dependencies, cubemap reflection and
blended draw order. A bounded per-composite signature cache skips only copies
whose source identity, generation, content version, dimensions and mip/slice
coordinates all match. Complete mip planning still validates every binding,
and freshness publishes only after ordered commands append. Eight extracted
production CPU tests exercise invalidation and failures under ASan/UBSan. The
GPU copy fixture passes 254 exact readbacks and 25 invalid-packet cases.

The earlier mip-cache-only intro captures show no useful reduction: 4.927 versus 4.925
subresource copies/frame and 56.24 versus 54.37 post-startup FPS in the two
runs. Both have 15 gaps over 50 ms. Individual compiler timings vary between
runs; this is not evidence of an intro FPS or hitch improvement. Evidence:
`run-baseline-720p/analysis.json` and `run-candidate-720p/analysis.json` under
`build/metal-cutscene-20261008/`.

Scripted camera updates occur per render frame, while interpolation snapshots
are captured once per simulation tick. The B30 intro uses camera-point
transitions and a Pelican-relative point, rather than the separate authored
camera-animation path. Its animation-frame quantization therefore does not
explain this intro. Compilation stalls can trigger the existing multi-tick
interpolation fallback and expose a catch-up jump; camera timing remains
unchanged.

## Pelican pan and beach arrival investigation, October 8

The full fixed-720p 90-second capture covers the intro and combat, with complete
packet/frame joins and a clean exit. A later capture with working camera markers,
`run-final-camera-markers/`, records the actual original camera requests:

| Simulation tick | Original point | Name | Transition ticks |
| --- | ---: | --- | ---: |
| 0 | 14 | `insertion_1b` | 0 |
| 60 | 18 | `insertion_2a` | 120 |
| 120 | 16 | `insertion_2b` | 90 |
| 210 | 17 | `insertion_3`, relative to the Pelican | 0 |

These request ticks are distinct from the first rendered frame after control
returns, around tick 1,067, following the 1,031-tick Pelican recording and dialogue
waits. The repeatable tick-97 hitch occurs during the pan, not at an authored
camera cut.

The 90-second capture records a 252 ms frame at tick 1,074 just after control
returns. Three fragment-library compilations take 194 ms, PSO creation 20 ms,
and GPU work only 4.46 ms. These particular vertex objects map to the original
screen/HUD shader family (table 3/4), distinct from the water shader families.
The runtime function cache finishes with 91 entries and 575,830 source bytes;
its 256-entry/8 MiB limits are not evicting these variants.

An equal-settings replay resets the original map inside the same process,
retaining shader and PSO caches. The user also observed that the replay removed
the large stutters while heavy-scene FPS drops remained. Maximum completed-frame
gaps in the matching original tick windows were:

| Window | First pass | Warm replay | Replay shader/PSO misses |
| --- | ---: | ---: | ---: |
| Initial pan, ticks 60--125 | 566.60 ms | 55.57 ms | 0 / 0 |
| Control return, ticks 1066--1080 | 224.95 ms | 35.58 ms | 0 / 0 |

Both columns come from the first and replay segments of
`run-fixed-720p-warm-replay/`, rather than the separate 90-second capture above.
These are window maxima from one Mac, with logging overhead and changing combat
workloads; they are not a universal frame-rate guarantee. Replay tick reset is
explicitly excluded from interval comparisons. No simulation, camera, shader
math, blend rounding or draw ordering was changed.

The replay's 79 warm frames with at least 800 draws average 926 original draws,
four submissions and 56.50 MB of packet bytes per frame. Their average frame
gap is 47.98 ms, with 20.50 ms host submission wall time, including 7.30 ms
packet-copy time, 4.13 ms preparation and 6.86 ms completion wait. GPU time is
4.46 ms and overlaps that wait. The corresponding heavy block allocates only
one visibility buffer per frame. Query allocation volume is low in that block;
packet copies and draw work are stronger measured candidates. Draw
expansion/emission and command data volume are
the next CPU costs to measure; the GPU remains another part of the budget.

Evidence: `run-fixed-720p-intro-90s/` and
`run-fixed-720p-warm-replay/replay-comparison.json` under
`build/metal-cutscene-20261008/`. Diagnostic camera requests now record original
point names, transition ticks and a separate original render counter. Exact
source fingerprints and full PSO miss keys disambiguate same-length variants.
Guest draw-phase timings exclude nested synchronous host submissions; optional
records are distinguished from zero costs by the analyzer. Diagnostic timing
calls/logging are included in subsequent captures.

### Learned startup warmup and one host packet copy

The host now saves exact emitted source, compiler contracts and successful PSO
descriptors to `Cache/MetalWarmup-v1.bin` under the existing save root. It prepares
those functions and pipelines at renderer startup, before gameplay. Full source
bytes and state authorize reuse; diagnostic fingerprints do not. The manifest
is bounded to 256 functions, 8 MiB of source and 1,024 pipelines. FIFO retirement
keeps learning new maps and drops dependent pipelines. Invalid or unavailable
cache entries use ordinary compilation. Only successfully completed packets
teach the manifest; rejected packets do not. Dirty data is saved atomically on
normal shutdown and when iOS backgrounds the game, with no per-frame disk writes.

On iOS, `port/ios/MetalStartup.bin` supplies first-launch coverage. This is a
version 2 manifest from the iPhone menu and multiplayer playtests, including
active camouflage and sniper zoom. It contains the renderer's generated Metal
source, compiler flags and pipeline descriptors only. At startup, the renderer
adds missing pipelines to a temporary copy of the learned plan, within the
same limits. Up to three workers compile functions on the current device.
Pipeline creation follows in order. The starter never replaces learned entries
on disk. Previously unseen combinations still compile on demand.

To refresh the starter, run a trusted local iOS build without the starter on
a fresh test container, exercise the target maps and effects, then background
the app. Export only `Library/Application Support/Halo/Cache/MetalWarmup-v1.bin`.
Review the emitted sources and pipeline coverage before replacing the starter.
Update the expected counts in `port/macos/tests/metal_function_cache.mm` and run
`PYTHONPATH=tools python3 -m unittest tools.test_metal_function_cache tools.test_metal_warmup_cache tools.test_ios_ipa`
on a Mac with Metal. This exercises the bundled sources, learned fallback,
and the sniper zoom regression. The following B30 measurements predate the
iOS starter.

Three fresh-process B30 captures use the same frozen diagnostic guest, original
assets, 720p, FXAA, interpolation, uncapped rendering and VSync off on an Apple
M5 Max. These captures enable audio. Each passes foreground, settings, complete
unique packet joins and clean-exit checks. The cold run learns 91 functions and
77 pipelines in a 580,278-byte manifest. Both warm launches prepare all of them
and record zero source compilations or PSO creations throughout gameplay.

| Original tick window, maximum frame gap | Cold | Startup warmup | Warmup and single copy |
| --- | ---: | ---: | ---: |
| Pan, 60--125 | 602.78 ms | 57.18 ms | 56.12 ms |
| Arrival, 1066--1080 | 225.27 ms | 38.70 ms | 34.83 ms |

The baseline warmup takes 4.30 seconds before gameplay. This moves learned
compilation work to startup; the first encounter with an unseen variant still
compiles normally. No source math, camera, simulation or draw ordering changes
are involved.

The single-copy host owns the same shared Metal buffer from the complete guest
copy through preflight, upload, geometry encoding and synchronous completion.
Bounds always use current packet bytes, including record and command-local
payload ranges. Partial guest copies reject before validation or execution.
Oversized valid packets retain the exact-size temporary-buffer path.

The two warm runs have 92 and 96 heavy-pan frames respectively (at least 800
draws, original ticks 3--125), averaging about 56 MB per frame. Combined copy and
preparation time falls from 9.88 to 7.83 ms, about 21%; accounting for packet
bytes gives a similar reduction. Average heavy-frame time changes from 44.93 to
43.00 ms. Post-tick-150 whole-capture FPS is 62.44 and 62.93, with different combat
draw counts; this does not establish a broad steady-FPS gain. These are one
paired capture on one Mac, with diagnostic timing overhead. Allocation moves
into the copy phase, so preparation alone is not an equal before/after metric.

The candidate's warm heavy frames still spend 11.22 ms expanding vertices and
6.30 ms emitting commands, out of 20.05 ms measured guest draw work. GPU work
averages 7.40 ms and overlaps completion waiting. These CPU costs remain useful
optimization targets; reducing packet copies does not eliminate every heavy
scene drop.

Headless tests with Metal validation preserve exact rendered bytes across cache
load, pipeline reuse, rejection and corrupt-cache fallback. The packet fixture
also mutates guest bytes after preflight and proves that execution uses the
owned host snapshot. Eight sanitizer checks cover logical extent, overflow,
retention and oversized allocation behavior.

Evidence is in `run-learned-cache-cold/`, `run-learned-cache-warm-baseline/` and
`run-learned-cache-warm-single-copy/` under `build/metal-cutscene-20261008/`.
Each contains binary/configuration provenance, the full log, `analysis.json`
and `cache-summary.json`. These captures predate the corrected camera-log
compile guard; their camera point timing is derived from the original script,
not camera marker records. The actual marker rows above come from
`run-final-camera-markers/launch.log`.

### Aligned vertex output and the A/B/A bracket

The CPU vertex-fetch helper now expands vertices directly into float-aligned
caller-owned expanded storage. This avoids one 256-byte stack-to-output copy per
vertex while retaining the fixed-register initialization and exact attribute conversions.
Arbitrarily unaligned output retains the stack-copy fallback. Source loads remain
safe for unaligned streams, and bounds and overlap checks complete before any
output is written. Simulation timing, camera updates and draw order are unchanged.

Three 60-second warm-cache captures bracket the aligned-output candidate with the
previous single-copy guest before and after it. They retain the same host,
settings and diagnostic scope described above. Each records zero runtime source
compilations and PSO creations. The matched heavy-pan window uses original ticks
3--125 and at least 800 draws per frame:

| Mean per heavy frame | Single copy, A | Aligned output, B | Single copy repeat, A |
| --- | ---: | ---: | ---: |
| Frames sampled | 96 | 102 | 99 |
| Original draws | 1,071 | 1,084 | 1,067 |
| Frame interval | 43.00 ms | 40.32 ms | 41.68 ms |
| Guest draw CPU work, excluding host submissions | 20.05 ms | 17.76 ms | 19.01 ms |
| Host packet copy plus preparation | 7.83 ms | 7.86 ms | 8.00 ms |

The improvement is concentrated in guest vertex work; the combined host copy and
preparation cost remains similar. Post-tick-150 FPS in these 60-second captures
is 62.93, 68.76 and 61.64 respectively. Combat draw counts and work vary, so those
whole-capture figures do not establish a universal 9--12% FPS improvement. The
bracket supports a narrower reduction in the measured heavy-pan CPU cost on this
Mac, with diagnostic logging included.

Nine CPU tests pass, covering exact conversions, aligned and unaligned output,
multi-stream strides, bounds, overlap rejection and sanitizer checks. The existing
126-draw captured-wire oracle is skipped because its frozen fixtures are missing;
there is no full-frame 126-draw parity proof for this change. The production helper
was compiled and linked with the actual ILP32 guest toolchain. These checks do not
establish complete visual fidelity.

The user confirmed that the white horizon line appears in the original intro and
is expected. No rendering behavior change was made for it. Screenshot captures
with readback overhead are excluded from the performance evidence above.

Evidence: `run-learned-cache-warm-single-copy/`,
`run-learned-cache-vertex-output/` and
`run-learned-cache-warm-single-copy-repeat/`, including their `analysis.json`,
`cache-summary.json` and frozen binary provenance, under
`build/metal-cutscene-20261008/`. The scoped guest rebuild is recorded in
`hitch-diagnostics-vertex-output/build.json`.

### GPU vertex decoding

The compact path copies each active stream's required original byte span once,
including its stride, and carries a 528-byte input description with fixed
register values. Indices retain the existing primitive conversion and rebasing.
The host validates the immutable command-local spans before encoding; raw packed
normal bits remain integers until the original shader unpack operation. Shader
and pipeline keys distinguish compact and expanded input, and warmup skips
compact-only entries when the experiment is disabled. Reading older version-1
warmup files remains supported; new files use version 2.

`tools/test_metal_vertex_decode.py` compares the production GPU decoder against
CPU fetch for all 20 declaration formats, all 65,536 signed-short values and all
256 byte values, unaligned streams, zero strides, fixed and missing attributes,
negative zero, subnormals and NaN-shaped packed normal words. Under the original
fast vertex compiler contract, 33,880,250 register comparisons match exactly.
All 67 original vertex programs compile with both zero and full packed masks
(134 compact shader libraries).

The same fixture packs production guest inputs, converts and rebases original
indices, and renders with original NV2A program 37 through the production host
encoder. RGBA8/BGRA8 color and Depth32 outputs match the CPU path byte for byte:
65,536 identical readback bytes with nonempty, varying coverage. Metal API
validation is clean. Focused pack, guest transport/ILP32, packet, draw-encoder,
function-cache and warmup-cache checks pass, including atomic malformed-packet
rejection and compact-only cache filtering. Scoped production guest and host
compile/link checks also pass.

These proofs cover the decoder and one original-program render comparison;
they do not establish complete retail-frame fidelity across maps. GPU input is
the default; setting `metal_gpu_vertex_decode = false` retains the CPU comparison
path while that coverage grows. This changes vertex input
preparation only; original shader instructions, 30 Hz simulation, draw ordering,
queries and synchronous packet completion retain their existing behavior.

Frozen binaries, build provenance and sequential Silent Cartographer captures
are under `build/gpu-vertex-20261008/` in the isolated
`codex/gpu-vertex-decode` worktree. Each accepted game capture includes its
configuration, foreground checks, clean exit, full launch log and joined frame
analysis. The initial cold learning run is excluded from performance comparisons.

The accepted captures use an Apple M5 Max on macOS 27.0.1, the same frozen
candidate host/guest, fullscreen FXAA, interpolation on, audio on, and VSync/frame
cap off. Runs last 75 seconds with isolated offline settings and diagnostic
logging. Source hashes matched the compiled candidate when the sweep completed.
These captures explicitly selected GPU or CPU input before GPU input became
the default. The
matched heavy opening window retains original ticks 3--125, at least 800 draws
per frame, complete packet coverage and warm shader/pipeline caches:

| Mean per heavy frame at 720p | CPU input, two runs | GPU input, two runs |
| --- | ---: | ---: |
| Original draws | 1,065--1,086 | 1,071--1,082 |
| Frame interval | 41.17--42.48 ms | 18.90--29.06 ms |
| Guest vertex preparation | 10.01--10.51 ms | 1.19--1.94 ms |
| Guest draw CPU work, excluding host submissions | 18.34--19.26 ms | 4.96--8.07 ms |
| Uploaded vertex input | 50.44--50.65 MB | 7.17--7.18 MB |
| Host packet copy plus preparation | 7.85--8.01 ms | 2.44--3.83 ms |

About 75% of draws use compact input in that window; smaller and immediate draws
retain CPU input. Host/GPU phases can overlap and should not be added together.
The spread between GPU captures supports reporting a range. Complete gameplay
workload outside the matched opening also varies between runs.

The requested resolution sweep repeats 1440p and includes the full drawable:

| Vertex path and rendered storage | FPS after tick 150 | Matched heavy opening FPS |
| --- | ---: | ---: |
| CPU, 1107x720 (two runs) | 65.99--69.01 | 23.54--24.29 |
| GPU, 1107x720 (two runs) | 98.10--114.86 | 34.41--52.91 |
| CPU, 2214x1440 | 59.25 | 23.24 |
| GPU, 2214x1440 (two runs) | 100.27--109.39 | 51.01--53.04 |
| GPU, native 3600x2338 | 112.27 | 49.61 |

The 1440p runs render four times the 720p pixels; native renders about 10.6 times
as many. Native-resolution gameplay has a 16.11 ms 95th-percentile frame interval
in this sample, but the heavy opening remains around 50 FPS. Whole-run variation
means the higher native average does not establish that native resolution costs
less. These are samples of one original map on one Mac, rather than a universal
FPS guarantee. Observed simulation remains approximately 30 Hz in every run.

`comparison.json` records exact figures and frozen binary provenance. The eight
accepted runs are `run-cpu-warm-a1/`, `run-gpu-warm-b1/`, `run-cpu-warm-a2/`,
`run-gpu-warm-b2/`, `run-cpu-1440/`, `run-gpu-1440/`,
`run-gpu-native/` and `run-gpu-1440-repeat/`. All complete with foreground checks,
clean guest/host exits and no renderer faults. Runtime cache misses outside the
matched window are retained in the evidence; the warmed matched-window filter
does not imply every complete capture has zero misses.

### Geometry reuse and bounded asynchronous submission

The next pass retains byte-verified compact geometry, skips unchanged setters
within a live encoder, and initially implemented an optional two-packet asynchronous queue.
Source mutations invalidate reuse even within a frame. Promotion on the second
identical use avoids allocation churn; bounded 32-byte comparisons replace the
guest runtime's slow byte-at-a-time comparison. An earlier cache candidate
reduced heavy-window throughput to 48 FPS and was rejected.

The final candidate was tested sequentially on the same M5 Max at 3600x2338,
using 75-second original Silent Cartographer captures with audio, FXAA,
interpolation, the FPS counter and logging enabled; VSync and the cap were off.
All three rows use the same frozen host/guest pair. The matched heavy window
uses ticks 3--125, at least 800 original draws, complete packet/GPU completion
coverage and warm shader/pipeline caches.

| Final candidate settings | Heavy opening GPU-end FPS | FPS after tick 150 | Uploaded vertex MB per heavy frame |
| --- | ---: | ---: | ---: |
| Both caches off, synchronous | 52.9 | 104.3 | 7.18 |
| Both caches on, synchronous (selected defaults) | 57.3 | 105.6 | 1.23 |
| Both caches on, asynchronous | 62.2 | 126.7 | 1.14 |

Synchronous reuse improves this heavy window by about 8%, with 83% fewer vertex
bytes and 54% fewer packet bytes. About 94% of compact draws reuse verified CPU
snapshots; retained geometry peaks near 44 MB. The asynchronous combination
improves heavy-window throughput by about 18%. These are one-map samples:
whole-gameplay baseline repeats range from 104 to 114 FPS, and the synchronous
cache run does not improve the 95th-percentile gameplay interval. Simulation
remains about 30 Hz. GPU-end throughput does not measure panel refresh or input
latency, so asynchronous submission stays off by default.

Metal API validation checks packet ownership while the GPU is held, two-buffer
reuse, third-packet waiting, query/readback/fence boundaries, atomic malformed
packet rejection, poisoned shutdown and geometry generation/lifetime handling.
The encoder fixture preserves all 15,656 color/depth/stencil/query checkpoint
bytes and the same 29 passes; cached binding setters fall from 1,121 to 808.
Targeted CPU checks include exact source-byte mutation detection, unaligned and
allocation-end sanitizer comparisons, ILP32 compilation and completion-log
coverage. These fixtures do not establish complete retail-frame parity.

This initial async implementation eliminates the measured submission wait, but
a remaining frame gap tracks the previous GPU's duration. Event pumping averages
only about 0.04 ms and does not explain it. The subsequent main-loop timing split
and visibility completion change are described below.

Evidence is under `build/metal-overlap-20261008/`: `comparison.json`,
`run-baseline-native-a2/`, `run-caches-native-f1/` and `run-combined-native-e2/`.
Each retains configuration, foreground checks, clean exits, launch logs and
joined frame analysis. `candidate-v3/build.json` binds scoped source and binary
hashes. Changed Metal units were rebuilt with the production host/ILP32 guest
toolchains; unchanged baseline objects were reused. The measured pair predates
the configuration-default change and explicitly selects each option.
`candidate-defaults/build.json` records the subsequent compile/link check of the
selected defaults; seven production configuration-parser checks confirm defaults,
explicit overrides and malformed-value handling. These are scoped renderer
builds used for the performance comparison.

The subsequent full dual-renderer app rebuild at `a3a257fa` plus these local
changes was installed into `/Applications/Halo OG.app`. The installed signature,
both guest hashes and BuildInfo match the built package; the previous app and
existing settings were preserved. `app-install-provenance.json` and
`app-build-install.log` in the same evidence directory record that validation.
The new caches use their enabled defaults; asynchronous submission remains off.
A running instance retains the previous binary until Halo is quit and reopened.

### Exact visibility completion without waiting for the remaining frame

Main-loop phase markers, gated by the existing `debug.gpu_stats` setting,
identify the remaining async stall before the first original draw. The original
frame-begin lens-flare collection calls `D3DDevice_GetVisibilityTestResult`;
its direct host readback drained all pending work even when no queued guest
packet remained to produce a `VisibilityCollect` flush record. An absent flush
record therefore did not exclude a query wait. Main-loop updates, statistics
and event processing do not explain this stall.

The async path now submits the completed lens-flare query group immediately
after its original submission point, before the remaining world/HUD drawing.
The host waits only through the submission containing that query's END and
returns the exact current query words and version. It retains later pending
packets and their resource ownership. Original draw order, query availability,
two-packet ownership limits and full attachment/fence boundaries are preserved.
Synchronous submission and non-native renderers retain their existing behavior.

Four sequential 20-second native-resolution B30 captures compare the frozen
initial async pair with this change. They use the same stock assets, learned
shader cache, audio, FXAA, interpolation, uncapped/VSync-off settings and
diagnostics. All pass foreground, settings, completion coverage and clean-exit
checks. Each matched heavy window covers every original tick 3--125, at least
800 draws per frame and warm shader/pipeline caches:

| Heavy opening, two runs per variant | Initial async | Exact query completion |
| --- | ---: | ---: |
| GPU-end FPS at 3600x2338 | 59.5--59.8 | 95.2--99.4 |
| Mean time before first draw | 7.085--7.115 ms | 0.338--0.350 ms |
| Packets per frame | 1 | 2 |

Pooled consecutive completed-GPU intervals give 59.64 versus 97.28 FPS, about
63% improvement in this window. Mean original draws differ by only 0.032%.
The new packets are `VisibilityReady` and `Present`; direct query readbacks
average 0.0073--0.0076 ms per heavy frame. All selected and post-tick-150 frames
remain cinematic. These short runs do not measure gameplay/combat FPS, panel
presentation or input latency. Observed post-startup simulation remains
29.960--30.028 Hz. Async stays off by default pending those separate checks.
Summed packet GPU work rises from 6.70--6.75 to 7.42--7.64 ms per heavy frame;
the throughput gain comes from overlap despite the extra submission cost.

The production packet fixture under Metal API validation returns the exact
query result while later drawing is held behind a shared event, retains its
owned packet bytes after guest mutation, and verifies a color readback still
drains the later packet. Native guest/host compilation passes; production
main/render compilation without the native Metal define has no references to
either new hook. All 26 analyzer checks pass. No full retail-frame or
multi-window runtime parity is established by these checks.
An isolated negative control restores the old full drain and fails exactly
the early-query assertion, with no Metal validation errors. Its source delta,
commands and result are in `query-boundary-negative-control/` below.

Evidence is in `build/metal-frame-gap-20261009/`: `comparison.json`,
`analyze_phases.py`, `run-async-phases-b1/`, `run-async-phases-b2/`,
`run-prefix-phases-c1/` and `run-prefix-phases-c2/`. Frozen `diagnostic/build.json`
and `prefix/build.json` bind the captured source and binary hashes. Each
capture's lone unattributed flush is its final
one-command `Exit` fence after the last frame, rather than missing frame work.

### Texture lookup and packet-local uniform reuse

Eight sequential 20-second B30 captures compare the two new caches separately,
together, and disabled. They use one frozen production host/guest pair, the
same stock assets and learned shaders, native 3600x2338 rendering, FXAA, audio,
interpolation and uncapped/VSync-off settings. Every run passes foreground,
settings, unique diagnostics, clean-exit and complete packet/GPU checks. The
heavy window includes every original tick 3--125, warm pipelines, at least
800 draws per frame and cinematic scene state.

| Completed-GPU throughput in the heavy opening | New caches disabled | Both enabled |
| --- | ---: | ---: |
| Synchronous, one matched pair | 56.92 FPS | 63.07 FPS |
| Asynchronous, two runs pooled | 97.45 FPS | 105.64 FPS |

The synchronous gain is 10.8%; the two async comparisons improve by 9.6% and
7.2%, with an 8.4% pooled gain. Mean original draw counts differ by 0.20% in
the synchronous pair and 0.052% in the pooled async comparison. Packet bytes
fall by about 28.7% in both modes. Texture preparation in the first isolated
comparison falls from 1.84 to 0.18 ms per heavy frame. Uniform reuse alone
reduces packet bytes from 5.84 to 4.09 MB per frame, with extra guest hashing
work; its standalone FPS remains within baseline repeat variation, so an
additional FPS gain beyond texture lookup is unproven. The combined result
includes that cost. Timings overlap and should not
be summed. Post-startup simulation is 29.969--30.047 Hz.

The combined async path has substantially higher throughput than synchronous
submission here. Async remains selectable pending gameplay input-latency and
visible-pacing checks; completed-GPU intervals do not establish either. These
short cinematic captures also do not establish combat or multiplayer gains.

The production CPU checks cover same-frame texture/palette edits, exact
lookup collisions, alias order, backing resize and resource retirement.
Uniform tests cover bitwise equality, soft/hard/count flush boundaries,
dictionary saturation and legacy oversized-draw fallback. The production
GPU fixture under Metal validation preserves exact pixels and query words
across expanded, compact and retained geometry inputs, rejects malformed or
cross-packet uniform references atomically, and retains async packet ownership.

Evidence is in `build/metal-texture-uniform-20261009/`: `summary.json`,
`comparison.json`, `analyze.py`, eight `run-*/` captures and
`candidate/build.json`. An initial probe run is retained under `excluded-*`:
counting every list step added baseline overhead, so the selected pair counts
lookup calls once instead. The dual-renderer app was rebuilt and installed at
`/Applications/Halo OG.app`; signature verification passes and its native guest
matches the measured pair. Settings are preserved. Installation fingerprints
are in `app-install-provenance.json`.
The earlier synchronous diagnostic fragment lost foreground to Messages and
remains failed; it is excluded from FPS comparisons. This is a scoped native
candidate build. It has not replaced the installed app described above.

### Native-resolution C10 indoor throughput

Subsequent performance work uses native resolution and one matched baseline
versus candidate, rather than a resolution/feature matrix. The user's C10 indoor
scene is preserved as a named private core. Restoring after foreground activation,
settling neutral input and checking BSP 2 and the saved camera gives both runs
the same original ticks 22663--23263. Both render 3600x2338 with FXAA, VSync,
interpolation, direct camera and asynchronous submission enabled.

The candidate indexes shader programs by their complete existing identity and
verifies exact equality after hashing. It also permits four owned packet buffers
while retaining the two-Present limit. Visibility prefixes no longer consume the
entire buffer budget before CPU preparation/encoding of the draw tail. Once two
presentations are pending, admission holds any further packet, including a query
prefix; exact query END waits and attachment/fence/shutdown drains are unchanged.

| Warm completed-GPU result | Before | Candidate |
| --- | ---: | ---: |
| Native throughput | 47.31 FPS | 70.64 FPS |
| p95 completion interval | 22.29 ms | 15.19 ms |
| Submission completion wait | 11.67 ms | 0 ms |
| Packet copy and storage acquisition | 11.95 ms | 0.12 ms |
| Guest shader-program lookup | 0.229 ms | 0.125 ms |

Throughput improves 49.3%. Draw/pass workloads differ by less than 0.05%, all
selected frames are warm and fully joined, and simulation remains approximately
30 Hz. Copy/storage acquisition and completion-wait counters overlap. The combined
comparison attributes most of the gain to removed submission stalls; total guest
draw CPU remains approximately 1.59 ms. It does not isolate each change's FPS gain
or establish physical input/display latency. A preceding matched C10 resolution
comparison showed no benefit from reducing 2160p to 1440p; it remains separate
from these native before/after results.

The production GPU fixture verifies four immutable snapshots, fifth-packet
waiting, a separate two-Present admission bound, exact visibility-prefix waits
and full readback/fence/shutdown boundaries under Metal validation. The headless
frame-budget case marks accepted GPU packets as presentations for admission
testing; it does not test onscreen presentation. Focused CPU regressions cover
full-key collisions and retained shader references, plus allocation failure and
bounded synchronous storage. The shader translator and draw order are unchanged.

Evidence is in `build/metal-c10-checkpoint-20261009/native-comparison.json`,
`candidate-source.json`, `candidate-build.log` and `run-native-{before,after}/`.
The measured candidate is installed at `/Applications/Halo OG.app`; its native
host/guest hashes and BuildInfo match, and signature verification passes. The
user's local playtest settings select Native height and async submission, with a
config backup recorded in the comparison manifest. Other settings and the original
profile remain intact. Async remains opt-in in the project defaults.

### Destination-independent replacement blend runs

Compatible ONE/ZERO/ADD draws now retain their render pass. Queries and all
destination-dependent blends keep their existing boundaries. The production
GPU fixture under Metal validation produces 20,008 identical checkpoint bytes
across isolated, reused and cached modes. Six fractional BGRA8 replacement
draws use one retained pass; full and complementary RGB/alpha masks both keep
the required store before fractional additive blending. Depth/stencil history
and the earlier additive regression also pass.

The candidate is built and installed at `/Applications/Halo OG.app`. Signature
verification passes, the native guest is unchanged, and normal configuration
and original profile hashes are preserved. A fresh native-resolution baseline
in the saved C10 room measures 66.70 completed-GPU FPS. The candidate capture
`run-replacement-after/` is excluded because the locked Mac prevented verified
foreground activation; no candidate FPS gain is established yet. Evidence is
in `build/metal-c10-checkpoint-20261009/replacement-{source,install}.json`,
`replacement-fixture.log`, `replacement-build.log` and
`run-replacement-before/`.

### Prepared draws and full-clear integration

A fresh matched C10 capture at native 3600x2338 compares the installed
replacement-blend build with retained draw preparation and compatible full-clear
integration. Both use the same saved core, camera, BSP, map, shader warmup and
async settings. All measured frames are warm, fully joined and continuously
foreground; simulation remains approximately 30 Hz.

| Completed capture | Before | Candidate |
| --- | ---: | ---: |
| Completed-GPU FPS | 74.62 | 74.31 |
| CPU preparation plus encoding | 6.20 ms | 5.50 ms |
| GPU work | 13.52 ms | 13.70 ms |

CPU preparation/encoding falls 11.3%, while this pair establishes no FPS gain.
Trimming both captures to their exact shared simulation-tick interior gives the
same conclusion. CPU/GPU intervals overlap, and individual feature gains are
not isolated. The draw-pass counter excludes standalone clear passes, so it
does not measure the total pass reduction from clear integration.

The production packet fixture under Metal validation compares full and
individual-aspect clear results against separate submissions and analytic
BGRA8/depth/stencil expectations. It covers masked channels, fractional additive
rounding, query/copy/attachment/footprint boundaries, retained preparation after
cache eviction and unchanged public validation. Existing async ownership and
readback cases pass. The encoder fixture retains 20,008 identical checkpoint
bytes across isolated, reused and cached modes.

Evidence is in `build/metal-c10-prepare-clear-20261014/comparison.json`,
`analyze.py`, `source.json`, `install.json` and `run-{before-active,after}/`.
The first `run-before/` attempt is excluded because window activation stalled.
The measured candidate is installed at `/Applications/Halo OG.app`; its
signature and host/guest fingerprints verify. Normal settings and all 34 saved
profile files are unchanged. This replaces the earlier installed candidate;
the pair does not measure the replacement-blend change separately.
