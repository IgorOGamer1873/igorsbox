/* Fusion facade: Minecraft's names, our own code (no Mojang code). */
package net.minecraft.fusion;

import org.teavm.interop.Address;
import org.teavm.interop.Import;
import org.teavm.interop.c.Include;

/** The translated module's channel: WebAssembly imports from Fusion (module "facade"). */
final class WasmChannel implements Host.Channel {
    public int nextEvent() { return nextEvent0(); }
    public void eventDone() { eventDone0(); }
    public String eventText() {
        byte[] b = new byte[512];
        int n = eventText0(Address.ofData(b), b.length);
        return Utf8.decode(b, Math.max(0, Math.min(n, b.length)));
    }
    public int eventInt(int index) { return eventInt0(index); }
    public void drawString(String text, int x, int y, int color) { byte[] b = Utf8.encode(text); drawString0(Address.ofData(b), b.length, x, y, color); }
    public void tooltipPiece(String text, int color) { byte[] b = Utf8.encode(text); tooltipPiece0(Address.ofData(b), b.length, color); }
    public void tooltipLineEnd() { tooltipLineEnd0(); }
    public String query(String key) {
        byte[] k = Utf8.encode(key), b = new byte[2048];
        int n = query0(Address.ofData(k), k.length, Address.ofData(b), b.length);
        return Utf8.decode(b, Math.max(0, Math.min(n, b.length)));
    }
    public void drawText(String text, int x, int y, int color, boolean shadow) { byte[] b = Utf8.encode(text); drawText0(Address.ofData(b), b.length, x, y, color, shadow ? 1 : 0); }
    public void drawSprite(String name, int x, int y, int w, int h, float u, float v, float uw, float vh, int color) {
        byte[] b = Utf8.encode(name); drawSprite0(Address.ofData(b), b.length, x, y, w, h, u, v, uw, vh, color);
    }
    public void fill(int x0, int y0, int x1, int y1, int color) { fill0(x0, y0, x1, y1, color); }
    public void drawItem(String id, int x, int y, int size) { byte[] b = Utf8.encode(id); drawItem0(Address.ofData(b), b.length, x, y, size); }

    @Import(name = "facade_next_event", module = "facade") @Include("facade.h") private static native int nextEvent0();
    @Import(name = "facade_event_done", module = "facade") @Include("facade.h") private static native void eventDone0();
    @Import(name = "facade_event_text", module = "facade") @Include("facade.h") private static native int eventText0(Address buf, int cap);
    @Import(name = "facade_event_int", module = "facade") @Include("facade.h") private static native int eventInt0(int index);
    @Import(name = "facade_draw_string", module = "facade") @Include("facade.h") private static native void drawString0(Address utf8, int len, int x, int y, int color);
    @Import(name = "facade_tooltip_piece", module = "facade") @Include("facade.h") private static native void tooltipPiece0(Address utf8, int len, int color);
    @Import(name = "facade_tooltip_line_end", module = "facade") @Include("facade.h") private static native void tooltipLineEnd0();
    @Import(name = "facade_query", module = "facade") @Include("facade.h") private static native int query0(Address key, int len, Address buf, int cap);
    @Import(name = "facade_draw_text", module = "facade") @Include("facade.h") private static native void drawText0(Address utf8, int len, int x, int y, int color, int shadow);
    @Import(name = "facade_draw_sprite", module = "facade") @Include("facade.h") private static native void drawSprite0(Address utf8, int len, int x, int y, int w, int h, float u, float v, float uw, float vh, int color);
    @Import(name = "facade_fill", module = "facade") @Include("facade.h") private static native void fill0(int x0, int y0, int x1, int y1, int color);
    @Import(name = "facade_draw_item", module = "facade") @Include("facade.h") private static native void drawItem0(Address utf8, int len, int x, int y, int size);
}
