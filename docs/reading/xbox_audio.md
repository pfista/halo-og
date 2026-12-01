# Xbox spatial audio

Set `audio.xbox_spatial = true` and `audio.reverb = true` before starting Halo OG to hear the Xbox room response. In an enclosed space, listen for the early reflections after a single shot and the longer decay after it. Moving between a hallway and an open area changes the delay and decay. With six-channel output, the reverb uses the front and rear speaker pairs. On stereo, each rear channel folds into the corresponding front channel at −3 dB.

With Xbox spatial audio enabled, mono 3D voices use directional filters and delays fitted to Xbox captures. On headphones, compare a stationary sound in front, behind, and above the listener. On 5.1, the filter distributes each ear’s signal between the front and rear pairs as the listener turns. Stereo music continues through the authored speaker mix.

With 5.1 output, stereo 3D sources keep their left and right channels as they move between the front and rear pairs. The center speaker stays silent for these sources. Menu and music sounds can still use the center speaker through their authored routing.

The optional mixer also filters the 5.1 low-frequency effects channel at 86 Hz. Stock Halo sends no signal to this channel. A map or audio fixture needs to route a signal there to make the filter audible.

OpenCE commit `176b10c58` adapted the room processor and bass filter from OpenH1. The room processor reconstructs the Xbox effects image in floating point at 24 kHz. The bass filter fits measurements of decoded Xbox surround output. OpenH1 contributors, including g0atbutt, supplied the calibration. [OpenH1 source revision](https://github.com/OpenH1/OpenH1/tree/6750db5a6c9716857bd1e63d9ec188a20c49f1d3)
