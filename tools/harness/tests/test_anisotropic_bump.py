"""The real configure_sampler (d3d8_gl.c): display.anisotropic_filtering sharpens the maps' textures with mip levels
that the game filters linearly, but not a palettized (P8) texture, which in the Xbox maps is only ever a bump map:
its finer levels at a grazing angle speckled the Covenant and Forerunner floors with single bright pixels that
multisampling cannot smooth. The texture's bind tells it which textures are P8."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import CHECK_FAILED, build, constant, function, mutated, read, run  # noqa: E402

CASES = ["base map", "bump map", "as before", "converted bump"]
SOURCE = "port/linux/src/d3d8_gl.c"

# a fault in the code and the case that must catch it
NEGATIVE_CONTROLS = {
    "bump-sharpened": (("&& world_texture &&", "&&"), "bump map"),
    "none-sharpened": (("requested > 1", "requested > 16"), "base map"),
    "target-sharpened": (("&& world_texture &&", "&&"), "as before"),
}


def generated(fault=None):
    source = read(SOURCE).replace("\r\n", "\n")
    config = "#define SAMPLER_STATE_WORDS %d\n" % constant(source, "SAMPLER_STATE_WORDS")
    code = function(source, "effective_texture_lod_bias") + "\n" + function(source, "configure_sampler") + "\n"
    code += function(read("port/linux/src/xgpu.h"), "xgpu_texture_supplies_bump") + "\n"
    if fault:
        code = mutated(code, *fault)
    return (("config.inc", config), ("under_test.inc", code))


def test_wired():
    """A texture's bind tells configure_sampler whether it is P8."""
    source = read(SOURCE).replace("\r\n", "\n")
    assert "description.format != D3DFMT_P8 &&" in source
    assert "!xgpu_texture_supplies_bump(stage, key->texture_modes," in source
    metal = read("port/linux/src/d3d8_metal.c")
    assert "resource->description.format==D3DFMT_P8 ||" in metal
    assert "xgpu_texture_supplies_bump(stage,D3D__RenderState" in metal


@pytest.mark.parametrize("case", CASES)
def test_case(case):
    status, output = run(build("anisotropic_bump", generated()), case)
    assert status == 0, output


@pytest.mark.parametrize("control", NEGATIVE_CONTROLS)
def test_negative_control(control):
    fault, case = NEGATIVE_CONTROLS[control]
    status, output = run(build("anisotropic_bump", generated(fault)), case)
    assert status == CHECK_FAILED, f"configure_sampler with a fault ({control}) passed '{case}'"
