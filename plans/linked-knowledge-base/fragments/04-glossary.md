# T04 glossary fragment — Hardware

## Language

### Hardware

**Unified memory**:
The single physical memory pool shared by a Spark's CPU and GPU, reported once rather than split into host RAM and GPU memory.
_Avoid_: VRAM (dedicated GPU memory separate from system RAM)

**Memory pressure**:
The percentage of time over the observed ten-second interval during which at least one task stalled waiting for memory.
_Avoid_: memory usage (allocated bytes rather than stall time)
