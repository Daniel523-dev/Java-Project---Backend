package frc.robot.subsystem;

import edu.wpi.first.wpilibj.smartdashboard.SmartDashboard;
import edu.wpi.first.wpilibj2.command.SubsystemBase;
import frc.robot.Constants;
import frc.robot.feature.ShooterFeature;
import frc.robot.io.MotorIO;
public final class ShooterSubsystem extends SubsystemBase {
    private final MotorIO motor;
    private final ShooterFeature feature = new ShooterFeature();
    public ShooterSubsystem(MotorIO motor) {
        if (motor == null) throw new NullPointerException("motor");
        this.motor = motor;
    }
    public void setTargetRPM(double rpm) { feature.setTargetRPM(rpm); }
    public double getTargetRPM() { return feature.getTargetRPM(); }
    public double getMeasuredRPM() { return feature.getMeasuredRPM(); }
    public boolean isReady() { return feature.isReady(); }
    public boolean isRunning() { return feature.isRunning(); }
    public ShooterFeature getFeature() { return feature; }
    public void start() { feature.start(); }
    public void stop() {
        feature.stop();
        motor.stop();
    }
    @Override
    public void periodic() {
        motor.update();
        if (feature.isRunning()) {
            motor.setPercent(feature.getTargetRPM() / Constants.Shooter.MAX_RPM);
            feature.updateMeasuredRPM(Math.abs(motor.getVelocity()));
        } else {
            motor.stop();
            feature.updateMeasuredRPM(0.0);
        }
        SmartDashboard.putNumber("Shooter/TargetRPM", feature.getTargetRPM());
        SmartDashboard.putNumber("Shooter/MeasuredRPM", feature.getMeasuredRPM());
        SmartDashboard.putBoolean("Shooter/Running", feature.isRunning());
        SmartDashboard.putBoolean("Shooter/Ready", feature.isReady());
        SmartDashboard.putString("Shooter/Report", feature.getReport());
    }
}