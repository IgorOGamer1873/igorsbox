package fcbridge;

import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import it.unimi.dsi.fastutil.objects.Object2IntLinkedOpenHashMap;
import it.unimi.dsi.fastutil.objects.Object2IntMap;
import java.lang.reflect.Field;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Optional;
import net.fabricmc.api.ModInitializer;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.fabricmc.fabric.impl.registry.sync.RemappableRegistry;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Registry;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.level.EmptyBlockGetter;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.material.FlowingFluid;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * FC Bridge (Fusion Compatibility), server side.
 * 1. Puts the mods' blocks and items in Fusion's order: after vanilla, blocks by (namespace, path), items by full id.
 *    Fusion numbers a content mod's entries that way, so both sides agree on every block-state and item id.
 * 2. Writes fc-content.json: what Igor's Box needs to make a Fusion content mod for each Fabric mod.
 */
public class FcBridge implements ModInitializer {
    static final Logger LOG = LoggerFactory.getLogger("fcbridge");
    static final int FORMAT = 1;

    @Override
    public void onInitialize() {
        ServerLifecycleEvents.SERVER_STARTING.register(server -> {
            try {
                int blocks = reorder(BuiltInRegistries.BLOCK, Comparator.comparing((Identifier id) -> id.getNamespace()).thenComparing(Identifier::getPath));
                int items = reorder(BuiltInRegistries.ITEM, Comparator.comparing(Identifier::toString));
                Path out = FabricLoader.getInstance().getGameDir().resolve("fc-content.json");
                Files.writeString(out, new GsonBuilder().setPrettyPrinting().disableHtmlEscaping().create().toJson(export()));
                LOG.info("FC Bridge: {} mod blocks and {} mod items in Fusion's order; wrote {}", blocks, items, out.getFileName());
            } catch (Exception e) {
                throw new RuntimeException("FC Bridge could not prepare the server for Fusion", e);
            }
        });
        // 0.4: the mods' menus need a level (a player to open them on), so they are written once the server started,
        // to fc-menus.json; a menu that cannot be made this way (one that needs data from the server) is left out
        ServerLifecycleEvents.SERVER_STARTING.register(server -> {
            try {
                Files.deleteIfExists(FabricLoader.getInstance().getGameDir().resolve("fc-menus.json"));
            } catch (Exception ignored) {
            }
        });
        ServerLifecycleEvents.SERVER_STARTED.register(server -> {
            try {
                JsonObject root = new JsonObject();
                root.addProperty("format", FORMAT);
                JsonArray menus = new JsonArray(), skipped = new JsonArray();
                var player = net.fabricmc.fabric.api.entity.FakePlayer.get(server.overworld());
                for (var type : BuiltInRegistries.MENU) {
                    Identifier id = BuiltInRegistries.MENU.getKey(type);
                    if (vanilla(id)) continue;
                    try {
                        JsonObject o = menu(type.create(0, player.getInventory()));
                        o.addProperty("id", id.toString());
                        menus.add(o);
                    } catch (Throwable t) {
                        JsonObject o = new JsonObject();
                        o.addProperty("id", id.toString());
                        o.addProperty("why", String.valueOf(t));
                        skipped.add(o);
                    }
                }
                // 0.5: a menu that needs the server's data (Fabric's ExtendedMenuType: a block position, a backpack...)
                // is made the way the server opens it, from its block's block entity. The entity is never placed in
                // the world: it only gets the level to read from, and its menu is laid out, then dropped.
                java.util.Set<String> done = new java.util.HashSet<>();
                for (var m : menus) done.add(m.getAsJsonObject().get("id").getAsString());
                for (Block block : BuiltInRegistries.BLOCK) {
                    if (!(block instanceof net.minecraft.world.level.block.EntityBlock eb) || vanilla(BuiltInRegistries.BLOCK.getKey(block))) continue;
                    try {
                        var be = eb.newBlockEntity(BlockPos.ZERO, block.defaultBlockState());
                        if (!(be instanceof net.minecraft.world.MenuProvider provider)) continue;
                        be.setLevel(server.overworld());
                        var m = provider.createMenu(0, player.getInventory(), player);
                        if (m == null) continue;
                        Identifier id = BuiltInRegistries.MENU.getKey(m.getType());
                        if (id == null || vanilla(id) || !done.add(id.toString())) continue;
                        JsonObject o = menu(m);
                        o.addProperty("id", id.toString());
                        o.addProperty("from", BuiltInRegistries.BLOCK.getKey(block).toString());
                        menus.add(o);
                    } catch (Throwable t) {
                        LOG.debug("FC Bridge: no menu from {}: {}", BuiltInRegistries.BLOCK.getKey(block), t.toString());
                    }
                }
                JsonArray still = new JsonArray();
                for (var s : skipped) if (!done.contains(s.getAsJsonObject().get("id").getAsString())) still.add(s);
                skipped = still;
                root.add("menus", menus);
                root.add("skipped", skipped);
                root.add("entities", entities(server.overworld()));
                Path out = FabricLoader.getInstance().getGameDir().resolve("fc-menus.json");
                Path tmp = out.resolveSibling("fc-menus.json.tmp");
                Files.writeString(tmp, new GsonBuilder().setPrettyPrinting().disableHtmlEscaping().create().toJson(root));
                Files.move(tmp, out, java.nio.file.StandardCopyOption.REPLACE_EXISTING, java.nio.file.StandardCopyOption.ATOMIC_MOVE);
                LOG.info("FC Bridge: {} mod menus for Fusion, {} left out; wrote {}", menus.size(), skipped.size(), out.getFileName());
            } catch (Throwable e) {
                LOG.error("FC Bridge could not write the mods' menus", e);
            }
        });
    }

    /**
     * 0.6: the mods' entity types, for Fusion to declare them (a vanilla mob as template, the mod's model drawn over
     * it). Each is made once without being added to the world, only to see what it is; one that cannot be made that
     * way is still listed, with what its type says.
     */
    static JsonArray entities(net.minecraft.server.level.ServerLevel level) {
        JsonArray out = new JsonArray();
        for (var type : BuiltInRegistries.ENTITY_TYPE) {
            Identifier id = BuiltInRegistries.ENTITY_TYPE.getKey(type);
            if (vanilla(id)) continue;
            JsonObject o = new JsonObject();
            o.addProperty("id", id.toString());
            o.addProperty("category", type.getCategory().getName());
            o.addProperty("width", type.getWidth());
            o.addProperty("height", type.getHeight());
            try {
                var e = type.create(level, net.minecraft.world.entity.EntitySpawnReason.LOAD);
                if (e != null) {
                    o.addProperty("class", e.getClass().getName());
                    o.addProperty("living", e instanceof net.minecraft.world.entity.LivingEntity);
                    o.addProperty("mob", e instanceof net.minecraft.world.entity.Mob);
                    if (e instanceof net.minecraft.world.entity.Mob mob) {
                        var nav = mob.getNavigation();
                        o.addProperty("flying", nav instanceof net.minecraft.world.entity.ai.navigation.FlyingPathNavigation);
                        o.addProperty("swimming", nav instanceof net.minecraft.world.entity.ai.navigation.WaterBoundPathNavigation);
                    }
                    e.discard();
                }
            } catch (Throwable t) {
                o.addProperty("why", String.valueOf(t));
            }
            try {
                if (net.minecraft.world.entity.ai.attributes.DefaultAttributes.hasSupplier(type)) {
                    @SuppressWarnings("unchecked")
                    var supplier = net.minecraft.world.entity.ai.attributes.DefaultAttributes.getSupplier(
                            (net.minecraft.world.entity.EntityType<? extends net.minecraft.world.entity.LivingEntity>) type);
                    if (supplier.hasAttribute(net.minecraft.world.entity.ai.attributes.Attributes.MAX_HEALTH))
                        o.addProperty("max_health", supplier.getBaseValue(net.minecraft.world.entity.ai.attributes.Attributes.MAX_HEALTH));
                    if (supplier.hasAttribute(net.minecraft.world.entity.ai.attributes.Attributes.MOVEMENT_SPEED))
                        o.addProperty("speed", supplier.getBaseValue(net.minecraft.world.entity.ai.attributes.Attributes.MOVEMENT_SPEED));
                }
            } catch (Throwable ignored) {
            }
            out.add(o);
        }
        return out;
    }

    /** A menu's slots as the screen places them: the container's first, then the player's 36 (main rows, hotbar). */
    static JsonObject menu(net.minecraft.world.inventory.AbstractContainerMenu m) throws Exception {
        JsonObject o = new JsonObject();
        JsonArray slots = new JsonArray(), results = new JsonArray(), player = new JsonArray();
        int container = 0;
        for (var slot : m.slots) {
            JsonArray at = new JsonArray();
            at.add(slot.x);
            at.add(slot.y);
            if (slot.container instanceof net.minecraft.world.entity.player.Inventory) {
                at.add(slot.getContainerSlot());
                player.add(at);
                continue;
            }
            if (player.size() > 0) throw new IllegalStateException("container slots after the player's");
            slots.add(at);
            if (slot.getSection() == net.minecraft.world.inventory.Slot.Section.RESULT) results.add(container);
            container++;
        }
        Field data = net.minecraft.world.inventory.AbstractContainerMenu.class.getDeclaredField("dataSlots");
        data.setAccessible(true);
        o.add("slots", slots);
        o.add("player", player);
        o.add("results", results);
        o.addProperty("data_slots", ((List<?>) data.get(m)).size());
        o.addProperty("class", m.getClass().getName());
        return o;
    }

    static boolean vanilla(Identifier id) {
        return id.getNamespace().equals("minecraft");
    }

    /** Vanilla keeps its ids (it registers first); the rest follow in the given order. -> how many were mod entries */
    static <T> int reorder(Registry<T> registry, Comparator<Identifier> order) throws Exception {
        List<Identifier> ids = new ArrayList<>(registry.keySet());
        ids.sort(Comparator.comparingInt(id -> registry.getId(registry.getValue(id))));
        List<Identifier> mods = new ArrayList<>();
        Object2IntMap<Identifier> map = new Object2IntLinkedOpenHashMap<>();
        int next = 0;
        for (Identifier id : ids) {
            if (vanilla(id)) {
                if (registry.getId(registry.getValue(id)) != next) {
                    throw new IllegalStateException("a vanilla entry is not where vanilla puts it: " + id);
                }
                map.put(id, next++);
            } else {
                mods.add(id);
            }
        }
        mods.sort(order);
        for (Identifier id : mods) map.put(id, next++);
        if (!mods.isEmpty()) ((RemappableRegistry) registry).remap(map, RemappableRegistry.RemapMode.AUTHORITATIVE);
        for (Identifier id : mods) {
            if (registry.getId(registry.getValue(id)) != map.getInt(id)) throw new IllegalStateException("remap did not take: " + id);
        }
        return mods.size();
    }

    // ---------- export ----------

    static List<List<String>> signature(Block b) {
        List<List<String>> out = new ArrayList<>();
        List<Property<?>> props = new ArrayList<>(b.getStateDefinition().getProperties());
        props.sort(Comparator.comparing(Property::getName));
        for (Property<?> p : props) {
            List<String> v = new ArrayList<>();
            v.add(p.getName());
            for (Object value : p.getPossibleValues()) v.add(name(p, value));
            out.add(v);
        }
        return out;
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    static String name(Property p, Object value) {
        return p.getName((Comparable) value);
    }

    static JsonObject stateMap(BlockState s) {
        JsonObject o = new JsonObject();
        List<Property<?>> props = new ArrayList<>(s.getProperties());
        props.sort(Comparator.comparing(Property::getName));
        for (Property<?> p : props) o.addProperty(p.getName(), name(p, s.getValue(p)));
        return o;
    }

    static JsonArray boxes(VoxelShape shape) {
        JsonArray a = new JsonArray();
        for (AABB box : shape.toAabbs()) {
            JsonArray b = new JsonArray();
            for (double d : new double[] {box.minX, box.minY, box.minZ, box.maxX, box.maxY, box.maxZ}) b.add(Math.round(d * 1e6) / 1e6);
            a.add(b);
        }
        return a;
    }

    static Optional<Object> soundSet(Block b) {
        try {
            Field f = BlockBehaviour.class.getDeclaredField("blockSoundSet");
            f.setAccessible(true);
            return ((Optional<?>) f.get(b)).map(k -> (Object) k);
        } catch (ReflectiveOperationException e) {
            return Optional.empty();
        }
    }

    /** Fusion takes a block's sounds from a vanilla block: the one with the same sound set (named like the set if there is one). */
    static Optional<String> sounds(Block b) {
        Optional<Object> set = soundSet(b);
        if (set.isEmpty()) return Optional.empty();
        String name = ((ResourceKey<?>) set.get()).identifier().getPath();
        String found = null;
        for (Block v : BuiltInRegistries.BLOCK) {
            Identifier id = BuiltInRegistries.BLOCK.getKey(v);
            if (!vanilla(id) || !soundSet(v).equals(set)) continue;
            if (id.getPath().equals(name)) return Optional.of(id.toString());
            if (found == null) found = id.toString();
        }
        return Optional.ofNullable(found);
    }

    /** The vanilla block with the same states, of the nearest class: its behaviour, shapes and states are the start. */
    static Block template(Block b) {
        List<List<String>> sig = signature(b);
        Block best = null;
        int bestScore = -1;
        for (Block v : BuiltInRegistries.BLOCK) {
            if (!vanilla(BuiltInRegistries.BLOCK.getKey(v)) || !signature(v).equals(sig)) continue;
            int score = 0;
            if (v.getClass() == b.getClass()) score += 100;
            else if (v.getClass().isAssignableFrom(b.getClass())) score += 50;
            BlockState vs = v.defaultBlockState(), bs = b.defaultBlockState();
            if (vs.getRenderShape() == bs.getRenderShape()) score += 10;
            if (boxes(vs.getShape(EmptyBlockGetter.INSTANCE, BlockPos.ZERO)).equals(boxes(bs.getShape(EmptyBlockGetter.INSTANCE, BlockPos.ZERO)))) score += 5;
            if (vs.canOcclude() == bs.canOcclude()) score += 2;
            if (score > bestScore) { best = v; bestScore = score; }
        }
        return best;
    }

    /** A fluid's number asked with no level (null), through its class's own method; null when it needs one. */
    static Integer ask(FlowingFluid f, String method, Class<?> arg) {
        for (Class<?> c = f.getClass(); c != null; c = c.getSuperclass()) {
            try {
                var m = c.getDeclaredMethod(method, arg);
                m.setAccessible(true);
                return (Integer) m.invoke(f, new Object[] {null});
            } catch (NoSuchMethodException e) {
                continue;
            } catch (Throwable t) {
                return null;
            }
        }
        return null;
    }

    static JsonObject export() {
        JsonObject root = new JsonObject();
        root.addProperty("format", FORMAT);
        root.addProperty("minecraft", net.minecraft.SharedConstants.getCurrentVersion().name());
        JsonArray blocks = new JsonArray(), items = new JsonArray();
        JsonObject jars = new JsonObject();
        for (Block b : BuiltInRegistries.BLOCK) {
            Identifier id = BuiltInRegistries.BLOCK.getKey(b);
            if (vanilla(id)) continue;
            JsonObject o = new JsonObject();
            o.addProperty("id", id.toString());
            o.addProperty("network_id", BuiltInRegistries.BLOCK.getId(b));
            o.addProperty("class", b.getClass().getName());
            List<BlockState> states = b.getStateDefinition().getPossibleStates();
            o.addProperty("first_state", Block.BLOCK_STATE_REGISTRY.getId(states.get(0)));
            o.addProperty("state_count", states.size());
            JsonArray props = new JsonArray();
            for (List<String> p : signature(b)) {
                JsonArray a = new JsonArray();
                p.forEach(a::add);
                props.add(a);
            }
            o.add("properties", props);
            o.add("default_state", stateMap(b.defaultBlockState()));
            Block t = template(b);
            o.addProperty("template", t == null ? null : BuiltInRegistries.BLOCK.getKey(t).toString());
            if (t != null) o.addProperty("template_item", BuiltInRegistries.ITEM.getKey(t.asItem()).toString());
            BlockState d = b.defaultBlockState();
            o.addProperty("hardness", d.getDestroySpeed(EmptyBlockGetter.INSTANCE, BlockPos.ZERO));
            o.addProperty("explosion_resistance", b.getExplosionResistance());
            o.addProperty("light", d.getLightEmission());
            o.addProperty("requires_tool", d.requiresCorrectToolForDrops());
            o.addProperty("friction", b.getFriction());
            o.addProperty("map_color", d.getMapColor(EmptyBlockGetter.INSTANCE, BlockPos.ZERO).id);
            o.addProperty("occludes", d.canOcclude());
            sounds(b).ifPresent(s -> o.addProperty("sounds", s));
            soundSet(b).ifPresent(k -> o.addProperty("sound_set", ((ResourceKey<?>) k).identifier().toString()));
            JsonArray outline = new JsonArray(), collision = new JsonArray(), light = new JsonArray(), maps = new JsonArray();
            for (BlockState s : states) {
                maps.add(stateMap(s));
                outline.add(boxes(s.getShape(EmptyBlockGetter.INSTANCE, BlockPos.ZERO)));
                collision.add(boxes(s.getCollisionShape(EmptyBlockGetter.INSTANCE, BlockPos.ZERO)));
                light.add(s.getLightEmission());
            }
            o.add("states", maps);
            o.add("outline", outline);
            o.add("collision", collision);
            o.add("state_light", light);
            if (t != null) {
                JsonArray tOutline = new JsonArray(), tCollision = new JsonArray();
                for (BlockState s : t.getStateDefinition().getPossibleStates()) {
                    tOutline.add(boxes(s.getShape(EmptyBlockGetter.INSTANCE, BlockPos.ZERO)));
                    tCollision.add(boxes(s.getCollisionShape(EmptyBlockGetter.INSTANCE, BlockPos.ZERO)));
                }
                o.addProperty("same_outline_as_template", tOutline.equals(outline));
                o.addProperty("same_collision_as_template", tCollision.equals(collision));
            }
            blocks.add(o);
        }
        for (Item i : BuiltInRegistries.ITEM) {
            Identifier id = BuiltInRegistries.ITEM.getKey(i);
            if (vanilla(id)) continue;
            JsonObject o = new JsonObject();
            o.addProperty("id", id.toString());
            o.addProperty("network_id", BuiltInRegistries.ITEM.getId(i));
            o.addProperty("class", i.getClass().getName());
            o.addProperty("max_stack_size", i.getDefaultMaxStackSize());
            Rarity r = i.components().get(DataComponents.RARITY);
            if (r != null) o.addProperty("rarity", r.getSerializedName());
            if (i instanceof BlockItem bi) o.addProperty("block", BuiltInRegistries.BLOCK.getKey(bi.getBlock()).toString());
            items.add(o);
        }
        for (var mod : FabricLoader.getInstance().getAllMods()) {
            var paths = mod.getOrigin().getKind() == net.fabricmc.loader.api.metadata.ModOrigin.Kind.PATH ? mod.getOrigin().getPaths() : List.<Path>of();
            if (paths.size() == 1 && paths.get(0).toString().endsWith(".jar")) {
                JsonObject j = new JsonObject();
                j.addProperty("version", mod.getMetadata().getVersion().getFriendlyString());
                j.addProperty("name", mod.getMetadata().getName());
                j.addProperty("path", paths.get(0).toAbsolutePath().toString());
                jars.add(mod.getMetadata().getId(), j);
            }
        }
        // a mod's fluids (source form only): their block and bucket, and how they flow when the mod's code says it
        // without a level (most return a constant); what throws is left out and Fusion's defaults (water's) stand
        JsonArray fluids = new JsonArray();
        for (Fluid f : BuiltInRegistries.FLUID) {
            Identifier id = BuiltInRegistries.FLUID.getKey(f);
            if (vanilla(id) || !(f instanceof FlowingFluid ff) || ff.getSource().getType() != f) continue;
            JsonObject o = new JsonObject();
            o.addProperty("id", id.toString());
            // the flowing form: the other fluid whose source is this one
            for (Fluid g : BuiltInRegistries.FLUID) {
                if (g != f && g instanceof FlowingFluid gf && gf.getSource().getType() == f) {
                    o.addProperty("flowing", BuiltInRegistries.FLUID.getKey(g).toString());
                    break;
                }
            }
            BlockState legacy = f.defaultFluidState().createLegacyBlock();
            o.addProperty("block", BuiltInRegistries.BLOCK.getKey(legacy.getBlock()).toString());
            o.addProperty("light", legacy.getLightEmission());
            var bucket = f.getBucket();
            if (bucket != null) o.addProperty("bucket", bucket.identifier().toString());
            for (String m : new String[] {"getTickDelay", "getDropOff", "getSlopeFindDistance"}) {
                Integer v = ask(ff, m, net.minecraft.world.level.LevelReader.class);
                if (v != null) o.addProperty(m, v);
            }
            fluids.add(o);
        }
        root.add("blocks", blocks);
        root.add("items", items);
        root.add("fluids", fluids);
        root.add("jars", jars);
        return root;
    }
}
