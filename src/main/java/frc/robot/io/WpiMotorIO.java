package frc.robot.io;
import edu.wpi.first.wpilibj.Encoder;
import edu.wpi.first.wpilibj.motorcontrol.MotorController;
public final class WpiMotorIO implements MotorIO {
    private final MotorController motor;
    private final Encoder encoder;
    private final double velocityScale;
    private final double positionScale;
    public WpiMotorIO(MotorController motor, Encoder encoder, double velocityScale, double positionScale) {
        if (motor == null) throw new NullPointerException("motor");
        this.motor = motor;
        this.encoder = encoder;
        this.velocityScale = velocityScale;
        this.positionScale = positionScale;
    }
    @Override
    public void setPercent(double percent) {
        if (!Double.isFinite(percent)) throw new IllegalArgumentException("Motor output must be finite");
        motor.set(Math.max(-1.0, Math.min(1.0, percent)));
    }
    @Override public double getPercent() { return motor.get(); }
    @Override public double getVelocity() { return encoder == null ? 0.0 : encoder.getRate() * velocityScale; }
    @Override public double getPosition() { return encoder == null ? 0.0 : encoder.getDistance() * positionScale; }
    @Override public void update() {}
    @Override
    public void stop() {
        motor.stopMotor();
    }
}
