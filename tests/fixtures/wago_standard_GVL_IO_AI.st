(*
    Generated global variable list
    Block   : GVL_IO_AI
    Profile : WAGO Standard
*)
GVL_IO_AI
VAR_GLOBAL
    // Analog RAW input declarations
    {attribute 'symbol' := 'none'}
    TankLevel_Raw                        AT %IW0       : INT     ; // Tank level sensor RAW source    // Scaled engineering values
    TankLevel_EU                         : REAL    ; // Tank level sensor Scaled value [m]    // Alarm and diagnostic flags
    TankLevel_Fault                      : BOOL    ; // Sensor fault alarm Diagnostic alarmEND_VAR
