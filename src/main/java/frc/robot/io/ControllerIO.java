package frc.robot.io;
public interface ControllerIO {
    double getAxis(int axis);
    boolean getButton(int button);
    boolean isConnected();
}