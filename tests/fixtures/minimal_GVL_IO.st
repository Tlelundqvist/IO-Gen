(*
    Generated global variable list
    Block   : GVL_IO
    Profile : Minimal
*)
GVL_IO
VAR_GLOBAL
    // Physical and internal declarations
    RunPermit                            : BOOL    ; // Internal run permit flag    RunFeedback                          AT %IX0.0     : BOOL    ; // Motor run feedback    FlowSetpoint                         AT %QW0       : REAL    ; // Flow rate setpoint    PumpStart                            AT %QX0.0     : BOOL    ; // Pump start command    // Scaled engineering values
    TankLevel_EU                         : REAL    ; // Tank level sensor Scaled value [m]END_VAR
