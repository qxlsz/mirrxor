"""Matched controls made from a window itself. Used in training folds and paired evaluation.

`shuffled` keeps the slow colour trend, amplitudes, and cross-ROI/channel correlations while
removing sustained cardiac rhythm (identical block-shuffling definition to v0.11).
`pair` returns a matched (noise-only, noise + physiological Beer-Lambert pulse, rate) tuple.
"""
import numpy as np

T = np.arange(600) / 30.0


def trend(x):
    """1.5 s moving mean per region and channel, matching the v0.4 local baseline."""
    return np.stack([np.convolve(np.pad(c, 22, mode='reflect'), np.ones(45)/45, 'valid')
                     for c in x.reshape(600, 9).T], 1).reshape(600, 3, 3)


def shuffled(rgb, rng):
    """Permute 0.27 to 0.67 s blocks of fast colour changes, identically across regions and channels."""
    slow = trend(rgb)
    cuts = np.cumsum(rng.integers(8, 21, 80))
    blocks = np.split(np.arange(600), cuts[cuts < 600])
    order = np.concatenate([blocks[i] for i in rng.permutation(len(blocks))])
    return slow + (rgb - slow)[order]


def burst(rng):
    """One 1 to 3 s disturbance shared by all regions, relative to mean colour."""
    centre, width = rng.uniform(0, 20), rng.uniform(1, 3)
    shape = np.exp(-.5*((T-centre)/(width/3))**2)*np.sin(2*np.pi*rng.uniform(.3, 3)*T+rng.uniform(0, 2*np.pi))
    return shape[:, None, None]*rng.normal(1, .3, (1, 3, 1))*rng.normal(1, .1, (1, 1, 3))


def pulse_wave(rng):
    """Known mean rate, up to 4 BPM drift, 2nd harmonic, and physiological Beer-Lambert skin cone."""
    rate, drift = rng.uniform(55, 165), rng.uniform(-4, 4)
    angle = 2*np.pi*(rate*T + drift*(T**2/40 - T/2))/60 + rng.uniform(0, 2*np.pi)
    h2 = rng.uniform(.05, .30)
    wave = np.sin(angle) + h2*np.sin(2*angle + rng.uniform(-1.0, 1.0))
    colour = np.array([rng.uniform(.20, .45), 1.0, rng.uniform(.18, .55)])
    return rate, wave[:, None, None]*colour*rng.uniform(.6, 1.4, (1, 3, 1))


def pair(rgb, rng):
    """(noise only, noise with a pulse, its rate). Same shuffled input and burst in half the pairs."""
    noise = shuffled(rgb, rng)
    mean = noise.mean(0)
    level = ((noise - trend(noise))/np.maximum(mean, 1.0))[:, :, 1].std()
    if rng.random() < .5:
        noise = noise + mean*level*rng.uniform(2, 8)*burst(rng)
    rate, wave = pulse_wave(rng)
    return noise, noise + mean*level*np.exp(rng.uniform(np.log(.15), np.log(1.5)))*wave, rate
