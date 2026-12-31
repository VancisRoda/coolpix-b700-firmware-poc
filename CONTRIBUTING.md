# Contributing

Issues and pull requests are welcome when they distinguish a file observation, a physical-camera observation, and an inference. Include the exact camera model and firmware version, the patch journal and output hash, the test action, and the observed result.

Do **not** upload Nikon firmware, a modified `firmware.bin`, camera media, device serial numbers, personal paths, credentials, or a memory dump containing private data. Use small summaries or independently reproducible scripts instead. Review the current [risks](docs/RISKS.md) before suggesting a physical flash.

For a proposed patch, bind it to a specific official source SHA-256. Check expected original bytes, every changed span, record sums, other-record identity, and output readback. A camera that boots is not enough to claim the feature works; document the menu, PTP behavior, and resulting captures when relevant.
