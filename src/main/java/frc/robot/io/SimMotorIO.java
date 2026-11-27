package frc.robot.io;
public final class SimMotorIO implements MotorIO {
    private final double maxVelocity;
    private final double positionRate;
    private double output;
    private double position;
    public SimMotorIO(double maxVelocity, double positionRate) {
        this.maxVelocity = Math.max(0.0, maxVelocity);
        this.positionRate = Math.max(0.0, positionRate);
    }
    @Override
    public void setPercent(double percent) {
        if (!Double.isFinite(percent)) throw new IllegalArgumentException("Motor output must be finite");
        output = Math.max(-1.0, Math.min(1.0, percent));
    }
    @Override public double getPercent() { return output; }
    @Override public double getVelocity() { return output * maxVelocity; }
    @Override public double getPosition() { return position; }
    @Override
    public void update() {
        position = Math.max(0.0, Math.min(100.0, position + output * positionRate * 0.02));
    }
    @Override public void stop() { output = 0.0; }
}