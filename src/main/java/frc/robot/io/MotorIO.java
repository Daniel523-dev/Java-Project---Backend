package frc.robot.io;
public interface MotorIO {
    void setPercent(double percent);
    double getPercent();
    double getVelocity();
    double getPosition();
    void update();
    void stop();
}