/* Fusion facade: Minecraft's names, our own code (no Mojang code). */

package net.minecraft.resources;

public final class Identifier implements Comparable<Identifier> {
    private final String namespace, path;

    private Identifier(String namespace, String path) { this.namespace = namespace; this.path = path; }

    public static Identifier fromNamespaceAndPath(String namespace, String path) { return new Identifier(namespace, path); }
    public static Identifier withDefaultNamespace(String path) { return new Identifier("minecraft", path); }
    public static Identifier parse(String id) {
        int i = id.indexOf(':');
        return i < 0 ? withDefaultNamespace(id) : new Identifier(i == 0 ? "minecraft" : id.substring(0, i), id.substring(i + 1));
    }
    public static Identifier tryParse(String id) { return id == null ? null : parse(id); }

    public String getNamespace() { return namespace; }
    public String getPath() { return path; }
    public String toLanguageKey() { return namespace + "." + path; }
    public String toLanguageKey(String type) { return type + "." + toLanguageKey(); }
    @Override public String toString() { return namespace + ":" + path; }
    @Override public boolean equals(Object o) { return o instanceof Identifier i && i.namespace.equals(namespace) && i.path.equals(path); }
    @Override public int hashCode() { return 31 * namespace.hashCode() + path.hashCode(); }
    @Override public int compareTo(Identifier o) { int c = path.compareTo(o.path); return c != 0 ? c : namespace.compareTo(o.namespace); }
}
