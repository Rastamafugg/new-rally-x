; Physical 8 KiB pages for the 512 KiB disk profile.
DISK_PAGE_BYTES equ $2000
DISK_TERRAIN_FIRST equ $00
DISK_TERRAIN_LAST equ $2f
DISK_STAGE_FIRST equ $08
DISK_STAGE_LAST equ $17
DISK_HANDOFF_PAGE equ $18
DISK_TILE_FIRST equ $30
DISK_TILE_SECOND equ $31
DISK_TILE_PITCH equ 96
DISK_TILE_SPLIT equ 84
DISK_AUDIO equ $32
DISK_PAINTER equ $33
DISK_CARS_0 equ $34
DISK_CARS_1 equ $35
DISK_GAME equ $36
DISK_TEXT equ $37
DISK_LOW equ $38
DISK_EXEC equ $39
DISK_HUD equ $3a
DISK_EFFECTS equ $3b
DISK_CARS_2 equ $3c
DISK_CARS_3 equ $3d
DISK_OWNER_0 equ $3e
DISK_OWNER_1 equ $3f

; Offsets within their respective pages.
DISK_ROAD_GRAPH equ $1900
DISK_AUDIO_STATE equ $0ea0
DISK_SETTINGS equ $1500
DISK_GATEWAYS equ $1600
DISK_PRESENTATION equ $1000
DISK_PATCHES equ $1c00
DISK_CAR_GUARD equ $10f0
DISK_CAR_SAVES equ $1100
DISK_CAR_METADATA equ $1460
DISK_CAR_END_GUARD equ $14f0
DISK_VECTORS equ $1e90

; The phase HUD keeps two 16-byte alignment records starting at $B080.
DISK_OWNER_HEADER_END equ $10a0
        ifgt DISK_OWNER_HEADER_END-DISK_CAR_GUARD
        error "Owner header overlaps the car save guard"
        endc
        ifne DISK_CAR_SAVES+6*144-DISK_CAR_METADATA
        error "Car save layout is inconsistent"
        endc
        ifge DISK_CAR_METADATA+18-DISK_CAR_END_GUARD
        error "Car metadata overlaps the end guard"
        endc
