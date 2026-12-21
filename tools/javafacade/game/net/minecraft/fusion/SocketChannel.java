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
 *  (colour, text), 'L' end of a tooltip line, 'E' event done. Only made on a real Java machine (never translated). */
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
