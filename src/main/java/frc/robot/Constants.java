package frc.robot;
public final class Constants {
    private Constants() {}
    public static final class Operator {
        public static final int CONTROLLER_PORT = 0;
        private Operator() {}
    }
    public static final class Hardware {
        public static final int SHOOTER_PWM = 0, CLIMBER_PWM = 1;
        public static final int SHOOTER_ENCODER_A = 0, SHOOTER_ENCODER_B = 1;
        public static final int CLIMBER_ENCODER_A = 2, CLIMBER_ENCODER_B = 3;
        public static final int SHOOTER_ENCODER_PULSES_PER_REV = 2048;
        public static final int CLIMBER_ENCODER_PULSES_PER_100_PERCENT = 4096;
        private Hardware() {}
    }
    public static final class Shooter {
        public static final double MAX_RPM = 5000.0, READY_TOLERANCE_RPM = 150.0, TEST_TARGET_RPM = 3500.0;
        private Shooter() {}
    }
    public static final class Climber {
        public static final double MAX_EXTENSION = 100.0, OUTPUT = 0.5;
        private Climber() {}
    }
}