"""How colour filters and camera colour processing change the oximetry ratio. Arithmetic only.

The pulse seen in a band is taken as blood absorption times light path. The path falls with the
square root of absorption, as in diffuse light transport, and stays fixed while saturation changes.
Channel shapes, colour matrix and signal levels are assumptions. Haemoglobin data are measured.
"""
import math

# Molar extinction of oxygenated and deoxygenated haemoglobin, 1/(cm M), by wavelength in nm.
# Compiled by Scott Prahl, https://omlc.org/spectra/hemoglobin/summary.html
EXTINCTION = {
    450: (62816, 103292), 460: (44480, 23388.8), 470: (33209.2, 16156.4), 480: (26629.2, 14550),
    490: (23684.4, 16684), 500: (20932.8, 20862), 510: (20035.2, 25773.6), 520: (24202.4, 31589.6),
    530: (39956.8, 39036.4), 540: (53236, 46592), 550: (43016, 53412), 560: (32613.2, 53788),
    570: (44496, 45072), 580: (50104, 37020), 590: (14400.8, 28324.4), 600: (3200, 14677.2),
    610: (1506, 9443.6), 620: (942, 6509.6), 630: (610, 5148.8), 640: (442, 4345.2),
    650: (368, 3750.12), 660: (319.6, 3226.56), 670: (294, 2795.12), 680: (277.6, 2407.92),
    690: (276, 2051.96), 700: (290, 1794.28), 940: (1214, 693.44)}


HIGH, LOW = .98, .80


def extinction(nm, saturation):
    bound, free = EXTINCTION[nm]
    return saturation * bound + (1 - saturation) * free


def pulse(weights, saturation):
    """Relative pulse strength of a band whose detected light has weights {nm: share}."""
    return math.fsum(w * extinction(nm, saturation) / math.sqrt(extinction(nm, HIGH))
                     for nm, w in weights.items()) / math.fsum(weights.values())


def ratio(first, second, saturation=HIGH):
    return pulse(first, saturation) / pulse(second, saturation)


def response(first, second, low=LOW):
    """Relative rise of the two-band ratio when saturation falls from 98% to `low`."""
    return ratio(first, second, low) / ratio(first, second) - 1


def leaky(nm, leak, other=540):
    """A narrow band that takes a share of its detected light from another wavelength."""
    return {nm: 1 - leak, other: leak}


def channel(center, width):
    """A Gaussian colour channel over the visible range."""
    return {nm: math.exp(-.5 * ((nm - center) / width) ** 2) for nm in EXTINCTION if nm <= 700}


def camera_ratio(swing, level, gains=(1, 1, 1), matrix=((1, 0, 0), (0, 1, 0), (0, 0, 1))):
    """Red over green ratio of swing/level after white-balance gains, then colour mixing."""
    def mixed(values):
        balanced = [g * v for g, v in zip(gains, values)]
        return [math.fsum(m * v for m, v in zip(row, balanced)) for row in matrix]

    ac, dc = mixed(swing), mixed(level)
    return (ac[0] / dc[0]) / (ac[1] / dc[1])


# One worked white-balance example. Swing is the pulse, level the steady brightness, per channel.
SWING, LEVEL = (.0012, .0060, .0021), (.60, .45, .30)
COOL, WARM = (2.0, 1, 1.5), (1.5, 1, 2.0)
MATRIX = ((1.2, -.15, -.05), (-.1, 1.2, -.1), (0, -.15, 1.15))


def summary():
    """The numbers quoted in the review."""
    red, green = {660: 1}, {530: 1}
    small_drop = response(red, green, .95)
    shift = camera_ratio(SWING, LEVEL, COOL, MATRIX) / camera_ratio(SWING, LEVEL, WARM, MATRIX) - 1
    return dict(
        response_660_940=response(red, {940: 1}), response_660_530=response(red, green),
        response_with_green_leak={str(leak): response(leaky(660, leak), green)
                                  for leak in (.02, .05, .10, .20)},
        response_broad_red_green=response(channel(600, 30), channel(535, 35)),
        red_over_green_at_98=ratio({680: 1}, {580: 1}),
        white_balance_gain_only=camera_ratio(SWING, LEVEL, COOL) / camera_ratio(SWING, LEVEL, WARM) - 1,
        white_balance_with_mixing=shift, response_98_to_95=small_drop,
        white_balance_as_saturation_points=3 * shift / small_drop)
