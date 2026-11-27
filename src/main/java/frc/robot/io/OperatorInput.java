package frc.robot.io;
import edu.wpi.first.wpilibj.XboxController;
public final class OperatorInput {
    private final XboxController physical;
    private boolean emulated;
    private double leftX, leftY, rightX, rightY, leftTrigger, rightTrigger;
    private int pov = -1;
    private boolean a, b, x, y, leftBumper, rightBumper, back, start, leftStick, rightStick;
    public OperatorInput(XboxController physical) { this.physical = physical; }
    public void setEmulated(boolean enabled, double leftX, double leftY, double rightX, double rightY,
            double leftTrigger, double rightTrigger, int pov, boolean a, boolean b, boolean x, boolean y,
            boolean leftBumper, boolean rightBumper, boolean back, boolean start, boolean leftStick, boolean rightStick) {
        this.emulated = enabled;
        this.leftX = clamp(leftX); this.leftY = clamp(leftY);
        this.rightX = clamp(rightX); this.rightY = clamp(rightY);
        this.leftTrigger = clamp01(leftTrigger); this.rightTrigger = clamp01(rightTrigger);
        this.pov = pov;
        this.a=a; this.b=b; this.x=x; this.y=y;
        this.leftBumper=leftBumper; this.rightBumper=rightBumper;
        this.back=back; this.start=start; this.leftStick=leftStick; this.rightStick=rightStick;
    }
    private static double clamp(double value) { return Math.max(-1.0, Math.min(1.0, value)); }
    private static double clamp01(double value) { return Math.max(0.0, Math.min(1.0, value)); }
    public boolean isEmulated() { return emulated; }
    public double getLeftX() { return emulated ? leftX : physical.getLeftX(); }
    public double getLeftY() { return emulated ? leftY : physical.getLeftY(); }
    public double getRightX() { return emulated ? rightX : physical.getRightX(); }
    public double getRightY() { return emulated ? rightY : physical.getRightY(); }
    public double getLeftTriggerAxis() { return emulated ? leftTrigger : physical.getLeftTriggerAxis(); }
    public double getRightTriggerAxis() { return emulated ? rightTrigger : physical.getRightTriggerAxis(); }
    public boolean getAButton() { return emulated ? a : physical.getAButton(); }
    public boolean getBButton() { return emulated ? b : physical.getBButton(); }
    public boolean getXButton() { return emulated ? x : physical.getXButton(); }
    public boolean getYButton() { return emulated ? y : physical.getYButton(); }
    public boolean getLeftBumper() { return emulated ? leftBumper : physical.getLeftBumper(); }
    public boolean getRightBumper() { return emulated ? rightBumper : physical.getRightBumper(); }
    public boolean getBackButton() { return emulated ? back : physical.getBackButton(); }
    public boolean getStartButton() { return emulated ? start : physical.getStartButton(); }
    public boolean getLeftStickButton() { return emulated ? leftStick : physical.getLeftStickButton(); }
    public boolean getRightStickButton() { return emulated ? rightStick : physical.getRightStickButton(); }
    public int getPOV() { return emulated ? pov : physical.getPOV(); }
}