/* Fusion facade of the Fabric API: Fabric's names, our own code. */
package net.fabricmc.fabric.api.event;

import java.util.ArrayList;
import java.util.List;
import net.minecraft.resources.Identifier;

public class Event<T> {
    public static final Identifier DEFAULT_PHASE = Identifier.fromNamespaceAndPath("fabric", "default");
    private final List<T> listeners = new ArrayList<>();

    public void register(T listener) { listeners.add(listener); }
    public void register(Identifier phase, T listener) { listeners.add(listener); }
    public List<T> fusionListeners() { return listeners; }
}
