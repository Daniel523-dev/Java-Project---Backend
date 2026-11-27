package frc.robot.subsystem;
import edu.wpi.first.wpilibj.smartdashboard.SmartDashboard;
import edu.wpi.first.wpilibj2.command.SubsystemBase;
import frc.robot.Constants;
import frc.robot.feature.ClimberFeature;
import frc.robot.io.MotorIO;
public final class ClimberSubsystem extends SubsystemBase {
    private final MotorIO motor;
    private final ClimberFeature feature = new ClimberFeature();
    public ClimberSubsystem(MotorIO motor) {
        if (motor == null) throw new NullPointerException("motor");
        this.motor = motor;
    }
    public ClimberFeature getFeature() { return feature; }
    public double getExtension() { return feature.getExtension(); }
    public ClimberFeature.Direction getDirection() { return feature.getDirection(); }
    public void extend() { feature.extend(); }
    public void retract() { feature.retract(); }
    public void stop() { feature.stop(); motor.stop(); }
    @Override public void periodic() {
        motor.update();
        double extension = Math.max(0.0, Math.min(Constants.Climber.MAX_EXTENSION, motor.getPosition()));
        feature.setExtension(extension);
        switch (feature.getDirection()) {
            case EXTEND -> { if (extension < Constants.Climber.MAX_EXTENSION) motor.setPercent(Constants.Climber.OUTPUT); else stop(); }
            case RETRACT -> { if (extension > 0.0) motor.setPercent(-Constants.Climber.OUTPUT); else stop(); }
            default -> motor.stop();
        }
        SmartDashboard.putNumber("Climber/ExtensionPercent", feature.getExtension());
        SmartDashboard.putString("Climber/Direction", feature.getDirection().name());
        SmartDashboard.putString("Climber/Report", feature.getReport());
    }
}