( workspaces_demo.nc - demonstrates switching between work coordinate )
( systems G54..G56, each cutting a different shape so the workspaces )
( are easy to tell apart in the 3D preview )
G21
G90
G17
F300

( ---- Workspace offsets: 60mm apart along X ---- )
G10 L2 P1 X0 Y0 Z0      ( G54 )
G10 L2 P2 X60 Y0 Z0     ( G55 )
G10 L2 P3 X120 Y0 Z0    ( G56 )

( ---- G54: a 20x20 square ---- )
G54
G0 Z10
G0 X0 Y0
G1 Z-2
G1 X20 Y0
G1 X20 Y20
G1 X0 Y20
G1 X0 Y0
G0 Z10

( ---- G55: a triangle, offset away from G54's square ---- )
G55
G0 X0 Y0
G1 Z-2
G1 X20 Y0
G1 X10 Y18
G1 X0 Y0
G0 Z10

( ---- G56: an octagon, offset again ---- )
G56
G0 X10 Y0
G1 Z-2
G1 X17 Y3
G1 X20 Y10
G1 X17 Y17
G1 X10 Y20
G1 X3 Y17
G1 X0 Y10
G1 X3 Y3
G1 X10 Y0
G0 Z10

( ---- back to G54 to finish ---- )
G54
G0 X0 Y0
G0 Z10

M02
