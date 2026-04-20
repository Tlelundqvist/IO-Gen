(*
    Generated global variable list
    Block   : GVL_IO
    Profile : Legacy Compatible
*)
GVL_IO
VAR_GLOBAL
    // Physical and internal declarations
    RunPermit                            : BOOL    ; // Internal run permit flag    RunFeedback                          AT %IX0.0     : BOOL    ; // Motor run feedback Normal state: NO    FlowSetpoint                         AT %QW0       : REAL    ; // Flow rate setpoint    PumpStart                            AT %QX0.0     : BOOL    ; // Pump start command Normal state: NO    // Analog RAW input declarations
    {attribute 'symbol' := 'none'}
    TankLevel_RAW                        AT %IW0       : INT     ; // Tank level sensor RAW source    // Scaled engineering values
    TankLevel                            : REAL    ; // Tank level sensor Scaled value [m]    // Alarm and diagnostic flags
    TankLevel_SensorFaultAlarm           : BOOL    ; // Sensor fault alarm Diagnostic alarmEND_VAR
