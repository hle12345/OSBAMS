# Offline exact-source ARM build receipt

**Scope:** software build evidence only. This receipt does not accept firmware,
authorize v3 emission, authorize hardware, or close any safety gate.

## Source

| Item | Exact value |
|---|---|
| Firmware SHA | `6028820b74f9d7866b6a3e94450b5aa53cdc114f` |
| Tree | `38ba50b00199d1aa6d71e0e7a8d4b51873fb9b88` |
| Parent | `4119a83739d3ea90a66ec32c1d0ddb8f6c62dab2` |
| Host command | `make -C Firmware/Tests clean run` |
| Host result | Exit `0`; 30 target markers; `193/193` session tests; `25/25` independent-timeout tests; v1/v2, safety, TC74 and target-stub checks passed |
| Host log SHA-256 | `cfb8b294cf8261a4d195ad5ee3dfc061790c1531c83190fd4490633e7a49c447` |

## Pinned build inputs

| Item | Exact value |
|---|---|
| Compiler | xPack GNU Arm Embedded GCC `15.2.1 20251203` |
| Compiler archive SHA-256 | `da6a49ad4003944b823c6c93702a8787c922ab34bd7e918ec0eaf6933a9b1ff6` |
| STM32CubeL4 | `82e7ade76252f4c973c9fc7515ebc42b850b7c0b`, clean checkout |
| Build command | `make -C Firmware/Target clean all TOOLCHAIN_PREFIX=<xpack>/bin/arm-none-eabi- CUBE_ROOT=<CubeL4> BUILD_DIR=<build>` |
| Build result | Exit `0` |

## Build evidence

`arm-none-eabi-size` reported:

```text
text 22248   data 92   bss 2896   dec 25236   hex 6294
```

The ELF has no undefined symbols. The vector section begins at `0x08000000`,
the observed reset handler is `0x0800439c`, and `_estack` is `0x20018000`.
There were 25 object files and 25 dependency `.d` files.

| Artifact | SHA-256 |
|---|---|
| `osbams_rev3.elf` | `c03c61b3df18128bbfa8dd1f4fc033aa018d3a94b7ce0cb928586f249b69e6da` |
| `osbams_rev3.bin` | `169a701881a283fef63432479688273b92c1dd33cc55eab11b8c7174c38e54e6` |
| `osbams_rev3.hex` | `52071bb85580609b94993e9b22dda2485bf799165ee13b3e7e19735eb4fe6e57` |
| `osbams_rev3.map` | `0754ac3b89ffea3a2404437c1dcc983dfae328fc98f00b5c49b081f2c44379ca` |

## Zero-policy result

- Dependency/map scan: no HAL/LL/RTOS findings; command succeeded.
- Object-symbol scan: no HAL/LL/RTOS findings; `nm` succeeded with exit `0`.
- Production source-code scan: zero findings.
- One raw source match was comment-only: `Firmware/Core/Src/tick.c:43`,
  referring to “an RTOS clock”.

## Warnings and limits

The linker emitted six warnings: `_read`, `_write`, `_close`, and `_lseek` are
not implemented under `nosys.specs`, plus an RWX LOAD-segment warning and its
associated linker note. These warnings require engineering disposition before
release acceptance.

Independent review `01a22eb5-26af-7060-b1ee-45e85e6ca2c1` still reports FAIL
for pending-reload monotonicity, completion-versus-poll timestamp comparison,
and stop-timeout idle/drain before later start and PA1 sequencing. Therefore
this receipt is **BUILD PASS / ACCEPTANCE NOT ACCEPTED**.

No flashing, battery connection, charging, load switching, contactor
operation, fabrication, purchasing, or production merge occurred.
