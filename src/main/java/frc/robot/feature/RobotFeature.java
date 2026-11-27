package frc.robot.feature;
public abstract class RobotFeature {
    private final String name;
    protected RobotFeature(String name) {
        if (name == null || name.isBlank()) throw new IllegalArgumentException("Feature name is required");
        this.name = name;
    }
    public final String getName() { return name; }
    public abstract void stop();
}