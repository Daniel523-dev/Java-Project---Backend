package frc.robot.feature;
import frc.robot.Constants;
public final class ShooterFeature extends RobotFeature implements Reportable {
    private double targetRPM;
    private double measuredRPM;
    private boolean running;
    public ShooterFeature() {
        super("Shooter");
        targetRPM = 0.0;
        measuredRPM = 0.0;
        running = false;
    }
    public void setTargetRPM(double rpm) {
        if (!Double.isFinite(rpm) || rpm < 0.0 || rpm > Constants.Shooter.MAX_RPM)
            throw new IllegalArgumentException("Target RPM must be between 0 and 5000");
        targetRPM = rpm;
    }
    public double getTargetRPM() { return targetRPM; }
    public double getMeasuredRPM() { return measuredRPM; }
    public boolean isRunning() { return running; }
    public boolean isReady() {
        return running && targetRPM > 0.0
            && Math.abs(measuredRPM - targetRPM) <= Constants.Shooter.READY_TOLERANCE_RPM;
    }
    public void updateMeasuredRPM(double rpm) {
        measuredRPM = Double.isFinite(rpm) ? Math.max(0.0, rpm) : 0.0;
    }
    public void start() { running = targetRPM > 0.0; }
    @Override
    public void stop() {
        running = false;
        measuredRPM = 0.0;
    }
    @Override
    public String getReport() {
        return String.format("Shooter: %s, measured %.0f RPM, target %.0f RPM, ready %s",
            running ? "running" : "stopped", measuredRPM, targetRPM, isReady());
    }
}