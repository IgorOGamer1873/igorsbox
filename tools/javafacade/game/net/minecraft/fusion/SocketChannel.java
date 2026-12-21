/* Fusion facade: Minecraft's names, our own code (no Mojang code). */
package net.minecraft.fusion;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.UnixDomainSocketAddress;
import java.nio.channels.Channels;
import java.nio.charset.StandardCharsets;

/** The real Java machine's channel: a Unix socket to Fusion. Fusion sends an event
 *  (kind u8, text u16+UTF-8, four i32); the answer is messages: 'D' draw (x, y, colour, text), 'P' tooltip piece
 *  (colour, text), 'L' end of a tooltip line, 'E' event done; 'T' text with a shadow flag, 'S' sprite, 'F' fill, 'I' item,
 *  'Q' a question (Fusion answers u16+UTF-8 at once). Only made on a real Java machine (never translated). */
public final class SocketChannel implements Host.Channel {
    private final DataInputStream in;
    private final DataOutputStream out;
    private String text = "";
    private final int[] ints = new int[4];

    public SocketChannel(String path) {
        try {
            java.nio.channels.SocketChannel ch = java.nio.channels.SocketChannel.open(UnixDomainSocketAddress.of(path));
            in = new DataInputStream(new BufferedInputStream(Channels.newInputStream(ch)));
            out = new DataOutputStream(new BufferedOutputStream(Channels.newOutputStream(ch)));
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    public int nextEvent() {
        try {
            int kind = in.readUnsignedByte();
            byte[] b = new byte[in.readUnsignedShort()];
            in.readFully(b);
            text = new String(b, StandardCharsets.UTF_8);
            for (int i = 0; i < 4; i++) ints[i] = in.readInt();
            return kind;
        } catch (IOException e) {
            return Host.STOP;
        }
    }

    public void eventDone() { send(() -> { out.writeByte('E'); out.flush(); }); }
    public String eventText() { return text; }
    public int eventInt(int index) { return index >= 0 && index < 4 ? ints[index] : 0; }
    public void drawString(String t, int x, int y, int color) { send(() -> { out.writeByte('D'); out.writeInt(x); out.writeInt(y); out.writeInt(color); str(t); }); }
    public void tooltipPiece(String t, int color) { send(() -> { out.writeByte('P'); out.writeInt(color); str(t); }); }
    public void tooltipLineEnd() { send(() -> out.writeByte('L')); }
    public void drawText(String t, int x, int y, int color, boolean shadow) {
        send(() -> { out.writeByte('T'); out.writeInt(x); out.writeInt(y); out.writeInt(color); out.writeInt(shadow ? 1 : 0); str(t); });
    }
    public void drawSprite(String name, int x, int y, int w, int h, float u, float v, float uw, float vh, int color) {
        send(() -> { out.writeByte('S'); out.writeInt(x); out.writeInt(y); out.writeInt(w); out.writeInt(h);
                     out.writeFloat(u); out.writeFloat(v); out.writeFloat(uw); out.writeFloat(vh); out.writeInt(color); str(name); });
    }
    public void fill(int x0, int y0, int x1, int y1, int color) {
        send(() -> { out.writeByte('F'); out.writeInt(x0); out.writeInt(y0); out.writeInt(x1); out.writeInt(y1); out.writeInt(color); });
    }
    public void drawItem(String id, int x, int y, int size) { send(() -> { out.writeByte('I'); out.writeInt(x); out.writeInt(y); out.writeInt(size); str(id); }); }
    /** Asks Fusion and waits for the answer (it comes back before anything else on the socket). */
    public String query(String key) {
        try {
            out.writeByte('Q'); str(key); out.flush();
            byte[] b = new byte[in.readUnsignedShort()];
            in.readFully(b);
            return new String(b, StandardCharsets.UTF_8);
        } catch (IOException e) {
            return "";
        }
    }

    private void str(String t) throws IOException {
        byte[] b = t.getBytes(StandardCharsets.UTF_8);
        int n = Math.min(b.length, 4096);
        out.writeShort(n); out.write(b, 0, n);
    }

    private interface Io { void run() throws IOException; }
    private static void send(Io io) {
        try { io.run(); } catch (IOException e) { throw new UncheckedIOException(e); }
    }
}
