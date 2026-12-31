# Next experiments

The goal is a **working control change**, rather than another patched descriptor that only advertises a value.

1. **Complete the `0x5010` value path offline.** [ARM emulation](../analysis/ptp_emulate.py) confirms that the setter accepts only its enumerated values; the `ptp-remap` variant maps +1666 to internal +20. The getter has no conversion for the +23 code proposed by `ptp-code23`, so that candidate needs more work before it can be treated as an exposure extension. Trace any bounds or conversion after the compact state byte reaches the image path, and map the PTP error path. Neither candidate has been installed. If the owner later chooses a physical test, the narrower remap is the first control-path experiment: compare PTP readback and matched captures with stock behavior.
2. **Trace the P-mode menu list.** The second 13-entry list at main-payload offset `0x68d244` was changed, yet the visible menu remained capped at +2.0 EV. Map the menu's actual source and the relationship between display options and internal exposure values.
3. **Design a narrowly scoped second patch only after both paths are understood.** Keep the official V1.6 hash gate, explicit expected bytes, length invariants, six record checks, and independent diff audit. Test acceptance and actual exposure with controlled captures and metadata before calling it a functional change.
4. **Return to 4K bitrate.** Trace the encoder rate source beyond video-mode geometry selectors, then compare matched moving clips before and after any future change. Current 74.7035 Mb/s is a one-clip baseline, not a rate-control target.
5. **Investigate recovery separately.** Official V1.6 was successfully reinstalled over modified V1.6 on this booting B700, restoring the stock PTP descriptor. There is still no V1.0 image, verified recovery from a failed boot, retail debug entry, or physical flash-reader procedure.

Evidence levels should remain explicit: offline structure, camera update-screen report, USB readback, menu behavior, and exposure in captured images are different claims. A new firmware image must not be called “working” from an offline checksum or descriptor alone.
