package frc.robot.io;
public interface GyroIO {
    double getAngleDegrees();
    double getRateDegreesPerSecond();
    void reset();
}