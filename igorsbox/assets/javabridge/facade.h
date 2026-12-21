#pragma once
#include <stdint.h>
/* What Fusion gives a translated mod (WebAssembly module "facade"). */
#define FACADE(name) __attribute__((import_module("facade"), import_name(#name)))
FACADE(next_event) int32_t facade_next_event(void);
FACADE(event_done) void facade_event_done(void);
FACADE(event_text) int32_t facade_event_text(void* buf, int32_t cap);
FACADE(event_int) int32_t facade_event_int(int32_t index);
FACADE(draw_string) void facade_draw_string(void* utf8, int32_t len, int32_t x, int32_t y, int32_t color);
FACADE(tooltip_piece) void facade_tooltip_piece(void* utf8, int32_t len, int32_t color);
FACADE(tooltip_line_end) void facade_tooltip_line_end(void);
