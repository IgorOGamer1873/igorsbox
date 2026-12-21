package net.minecraft.client.main;

import java.io.File;
import net.minecraft.client.Minecraft;

public class Main {
    public static void main(String[] args) {
        new Minecraft(new File(".")).run();
    }
}
