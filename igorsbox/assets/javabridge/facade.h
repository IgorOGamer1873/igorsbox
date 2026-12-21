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
FACADE(query) int32_t facade_query(void* key, int32_t len, void* buf, int32_t cap);
FACADE(draw_text) void facade_draw_text(void* utf8, int32_t len, int32_t x, int32_t y, int32_t color, int32_t shadow);
FACADE(draw_sprite) void facade_draw_sprite(void* utf8, int32_t len, int32_t x, int32_t y, int32_t w, int32_t h, float u, float v, float uw, float vh, int32_t color);
FACADE(fill) void facade_fill(int32_t x0, int32_t y0, int32_t x1, int32_t y1, int32_t color);
FACADE(draw_item) void facade_draw_item(void* utf8, int32_t len, int32_t x, int32_t y, int32_t size);
