# Listener motion and Doppler

With `audio.xbox_spatial = true`, the mixer uses motion along the line
between a mono 3D sound and the listener to change its pitch. A Banshee
approaching a stationary player rises in pitch and falls as it passes.
The same calculation applies to headphones and six-speaker output.
Positioned stereo assets require the additional `audio.stereo_doppler`
option. Both settings default to false.

For a camera following a vehicle, the sound manager calculates velocity
at the camera's position from the vehicle's translation and rotation. An
attached engine sound uses the same calculation at its attachment point.
Two points fixed to one turning body have zero relative velocity along
the line joining them. This keeps the engine pitch steady for its rider,
including when the player swings the chase camera around the vehicle.

Scripted and free cameras use the displacement of the focus between
simulation ticks. Using frame time for that displacement makes the pitch
depend on refresh rate. For example, one 30 Hz tick covers almost five
frames at 144 Hz. Explicit cuts, map changes and checkpoint camera resets
discard motion history. Losing a listener, changing the player in its
slot or moving backwards in game time also starts a fresh measurement.
A teleport exceeding the displacement threshold contributes zero velocity
for that tick. Smooth camera travel retains its history.

The listener and camera regression cases are in the [listener-motion fixture](../../tools/harness/tests/test_listener_motion.py).
