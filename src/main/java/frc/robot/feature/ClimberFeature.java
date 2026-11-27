package frc.robot.feature;
import frc.robot.Constants;
public final class ClimberFeature extends RobotFeature implements Reportable {
    public enum Direction { STOPPED, EXTEND, RETRACT }
    private double extension;
    private Direction direction;
    public ClimberFeature() {
        super("Climber");
        extension = 0.0;
        direction = Direction.STOPPED;
    }
    public void setExtension(double percent) {
        if (!Double.isFinite(percent) || percent < 0.0 || percent > Constants.Climber.MAX_EXTENSION)
            throw new IllegalArgumentException("Extension must be between 0 and 100 percent");
        extension = percent;
    }
    public double getExtension() { return extension; }
    public Direction getDirection() { return direction; }
    public void extend() { direction = Direction.EXTEND; }
    public void retract() { direction = Direction.RETRACT; }
    @Override
    public void stop() { direction = Direction.STOPPED; }
    @Override
    public String getReport() {
        return String.format("Climber: %s, extension %.1f%%", direction, extension);
    }
}