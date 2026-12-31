# Next experiments

The goal is a **working control change**, rather than another patched descriptor that only advertises a value.

1. **Test the `0x5010` value path.** A handler at `0x0010bb0c` has a branch for `0x5010` at `0x0010bd34` and enumerates values through ±2000 independently of the advertised descriptor. The state byte reaches routines at `0x00140580` and `0x00140590`. First compare +1666 input mapped to the already supported +20 code against stock behavior, with PTP readback and matched image captures. Only then consider the separately built +23 candidate. Neither candidate has been installed.
2. **Trace the P-mode menu list.** The second 13-entry list at main-payload offset `0x68d244` was changed, yet the visible menu remained capped at +2.0 EV. Map the menu's actual source and the relationship between display options and internal exposure values.
3. **Design a narrowly scoped second patch only after both paths are understood.** Keep the official V1.6 hash gate, explicit expected bytes, length invariants, six record checks, and independent diff audit. Test acceptance and actual exposure with controlled captures and metadata before calling it a functional change.
4. **Return to 4K bitrate.** Trace the encoder rate source beyond video-mode geometry selectors, then compare matched moving clips before and after any future change. Current 74.7035 Mb/s is a one-clip baseline, not a rate-control target.
5. **Investigate recovery separately.** Official V1.6 was successfully reinstalled over modified V1.6 on this booting B700, restoring the stock PTP descriptor. There is still no V1.0 image, verified recovery from a failed boot, retail debug entry, or physical flash-reader procedure.

Evidence levels should remain explicit: offline structure, camera update-screen report, USB readback, menu behavior, and exposure in captured images are different claims. A new firmware image must not be called “working” from an offline checksum or descriptor alone.
