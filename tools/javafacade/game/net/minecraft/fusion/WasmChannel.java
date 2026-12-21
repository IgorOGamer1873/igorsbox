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

    @Import(name = "facade_next_event", module = "facade") @Include("facade.h") private static native int nextEvent0();
    @Import(name = "facade_event_done", module = "facade") @Include("facade.h") private static native void eventDone0();
    @Import(name = "facade_event_text", module = "facade") @Include("facade.h") private static native int eventText0(Address buf, int cap);
    @Import(name = "facade_event_int", module = "facade") @Include("facade.h") private static native int eventInt0(int index);
    @Import(name = "facade_draw_string", module = "facade") @Include("facade.h") private static native void drawString0(Address utf8, int len, int x, int y, int color);
    @Import(name = "facade_tooltip_piece", module = "facade") @Include("facade.h") private static native void tooltipPiece0(Address utf8, int len, int color);
    @Import(name = "facade_tooltip_line_end", module = "facade") @Include("facade.h") private static native void tooltipLineEnd0();
}
