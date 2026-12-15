        pragma nodollarlocal,6809
        setdp $00

INIT0   equ $ff90
INIT1   equ $ff91
GIRQ    equ $ff92
GFIRQ   equ $ff93
VMODE   equ $ff98
VRES    equ $ff99
BORDER  equ $ff9a
VOFF    equ $ff9d
HOFF    equ $ff9f
MMU     equ $ffa0
PALETTE equ $ffb0
BANK    equ $ff40
VBORD   equ $08
SOURCE  equ $20
OWNER_A equ $10
OWNER_B equ $18
VIEW_H  equ 225
LEFT_X  equ 2                   ; x values are in packed bytes
RIGHT_X equ 38
TOP_Y   equ 2
BOTTOM_Y equ 26
GUARD   equ 247

        ifdef BOOT
        org $c000
        fcc "DK"
        orcc #$50
        clr INIT1
        lda #$38
        sta MMU
        lda #$39
        sta MMU+1
        lda #$6c                ; MMU, GIME IRQ, standard 32 KiB cart mapping
        sta INIT0
        sta $ffde
        sta $ffd9
        clr GIRQ
        clr GFIRQ
        lds #$1fff
        clra
        tfr a,dp
        ldx #$c200
        ldu #$2000
boot_runtime
        lda ,x+
        sta ,u+
        cmpu #$2000+RUNTIME_BYTES
        blo boot_runtime
        lda #$2f
        sta MMU+5
        ldu #$a000
boot_overlay
        lda ,x+
        sta ,u+
        cmpu #$a000+OVERLAY_BYTES
        blo boot_overlay
        ldx #loader
        ldu #$0200
boot_loader
        lda ,x+
        sta ,u+
        cmpx #loader_end
        blo boot_loader
        jmp $0200

; This entire block executes at $0200 so bank switching cannot unmap it.
loader
        leay stream_table,pcr
boot_page
        lda ,y+
        sta BANK
        lda ,y+
        sta MMU+2
        ldx ,y++
        ldu #$4000
boot_packet
        ldb ,x+
        bmi boot_repeat
        incb
boot_literal_byte
        lda ,x+
        sta ,u+
        decb
        bne boot_literal_byte
        bra boot_packet_done
boot_repeat
        andb #$7f
        incb
        lda ,x+
boot_repeat_byte
        sta ,u+
        decb
        bne boot_repeat_byte
boot_packet_done
        cmpu #$6000
        blo boot_packet
        cmpy #$0200+loader_end-loader
        blo boot_page
        clr BANK
        lda #$2f
        sta MMU+6
        sta $ffdf               ; TY=1, all RAM
        jmp $2000
        include "boot.inc"
loader_end

        else

; Fixed RAM. Each video owner has its own previous camera and overlay saves.
camera_x equ $00
camera_y equ $01
dir_x    equ $02
dir_y    equ $03
owner    equ $04
page     equ $06
tick     equ $07
profiler equ $08
manual   equ $09
held     equ $0a
pressed  equ $0b
keys     equ $0c
row      equ $0d
last_row equ $0e
column   equ $0f
width    equ $10
index    equ $11
base_x   equ $12
base_y   equ $13
base_t   equ $14
save_ptr equ $17
old_x    equ 0
old_y    equ 1
old_t    equ 2
valid    equ 3
static_save equ $500
vehicle_save equ $100
dynamic_save equ $980
state_a  equ $0400
state_b  equ $1000

        include "hud_layout.inc"
hud_mode equ $20
fields equ $21
sim_field equ $22
elapsed equ $23
fraction equ $24
phase equ $25
car_x equ $27
car_y equ $28
pose equ $29
scan equ $2a
player_phase equ $2b
player_fraction equ $2d
reverse equ $2e
request equ $2f
radar_flash equ $30
car_state equ $40
old_mode equ 4
old_cars equ $10

        org $2000
runtime
        ldx #0
clear_dp
        clr ,x+
        cmpx #$100
        blo clear_dp
        clr state_a+valid
        clr state_b+valid
        ldd #0
        std phase
        clr fraction
        jsr update_cars
        lda #LEFT_X
        sta camera_x
        lda #TOP_Y
        sta camera_y
        ldx #demo_palette
        ldy #PALETTE
load_palette
        ldd ,x++
        std ,y++
        cmpy #PALETTE+16
        blo load_palette
        clr BORDER
        clr $ff9c
        jsr keyboard_init
        ldx #state_b
        stx owner
        bsr next_owner
        jsr seed_video
        bsr next_owner
        jsr seed_video
        lda #$80
        sta VMODE
        lda #$7e
        sta VRES
        jsr flip_video
        ldd #field_irq
        std $010d
        lda #$7e
        sta $010c
        lda #$34
        sta $ff01
        sta $ff03
        sta $ff21
        sta $ff23
        lda $ff00
        lda $ff20
        lda #VBORD
        sta GIRQ
        andcc #$ef
        jsr wait_fresh_blank
        bra frame_start

next_owner
        ldx #state_a
        lda #OWNER_A
        cmpx owner
        bne owner_selected
        ldx #state_b
        lda #OWNER_B
owner_selected
        stx owner
        sta page
        rts

; Clear stale VBORD after rendering. All three offset writes then land in
; the next blank, even when rendering takes longer than one refresh.
field_irq
        lda GIRQ
        bita #VBORD
        beq irq_done
        inc fields
irq_done
        rti
wait_fresh_blank
        lda fields
wait_blank
        cmpa fields
        beq wait_blank
        rts

frame_start
        tst profiler
        beq no_profile_start
        lda #$36
        sta BORDER
no_profile_start
        jsr next_owner
        jsr input
        jsr simulation
        inc tick
sprite_restore_start
        jsr restore_sprites
hud_erase_start
        jsr erase_hud
edge_start
        jsr stream_edges
hud_draw_start
        jsr get_new
        tst hud_mode
        beq sparse_draw
        jsr fill_panel
sparse_draw
        jsr draw_static_hud
radar_start
        clra
        jsr hud_dynamic
sprite_draw_start
        jsr draw_sprites
        ldx owner
        ldd camera_x
        std old_x,x
        lda tick
        sta old_t,x
        lda hud_mode
        sta old_mode,x
        lda #1
        sta valid,x
        clr BORDER
frame_end
        jsr wait_fresh_blank
flip_start
        jsr flip_video
flip_end
        bra frame_start
flip_video
        lda page
        lsla
        lsla
        ldb camera_y
        lsrb
        lsrb
        lsrb
        pshs b
        adda ,s+
        ldb camera_y
        lslb
        lslb
        lslb
        lslb
        lslb
        std VOFF
        lda camera_x
        lsra
        ora #$80
        sta HOFF
        rts
map_row
        pshs d
        lsra
        lsra
        lsra
        lsra
        lsra
        adda #SOURCE
        sta MMU+4
        inca
        sta MMU+5
        deca
        suba #SOURCE
        adda page
        sta MMU+2
        inca
        sta MMU+3
        puls d
        anda #$1f
        ora #$80
        tfr d,u
        anda #$1f
        ora #$40
        tfr d,x
        rts
seed_video
        clr row
seed_guard
        lda row
        ldb #GUARD
        jsr map_row
        ldd #$a55a
        std ,x
        inc row
        bne seed_guard
        ldx owner
        ldd camera_x
        std old_x,x
        lda camera_y
        sta row
        adda #VIEW_H
        sta last_row
        bra stream_rows
stream_edges
        ldx owner
        lda camera_y
        cmpa old_y,x
        beq stream_columns
        blo scroll_up
        adda #VIEW_H
        sta last_row
        lda old_y,x
        adda #VIEW_H
        bra vertical_present
scroll_up
        ldb old_y,x
        stb last_row
vertical_present
        sta row
        jsr stream_rows
stream_columns
        ldx owner
        lda camera_x
        suba old_x,x
        beq no_columns
        bcs scroll_left
        sta width
        lda old_x,x
        adda #160
        bra horizontal_present
scroll_left
        nega
        sta width
        lda camera_x
horizontal_present
        sta column
        lda camera_y
        sta row
        adda #VIEW_H-1
        sta last_row
column_band
        lda row
        ldb column
        jsr map_row
        ldb width
column_bytes
        lda ,u+
        sta ,x+
        decb
        bne column_bytes
        inc row
        lda row
        cmpa last_row
        bls column_band
no_columns
        rts
stream_rows
        lda row
        ldb camera_x
        jsr map_row
        include "copy_row.inc"
        inc row
        lda row
        cmpa last_row
        lbne stream_rows
        rts
get_old
        ldx owner
        ldd old_x,x
        std base_x
        lda old_t,x
        sta base_t
        tst valid,x
        rts
get_new
        ldd camera_x
        std base_x
        lda tick
        sta base_t
        rts
sprite_address
        lda index
        ldb #3
        mul
        ldx #car_state
        leax d,x
        lda ,x
        sta car_y
        ldb 1,x
        stb car_x
        lda 2,x
        sta pose
        ldu owner
        lda index
        ldb #3
        mul
        leau d,u
        lda car_y
        ldb car_x
        std old_cars,u
        lda pose
        sta old_cars+2,u
        lda car_y
        ldb car_x
        lsrb
        jsr map_row
        lda index
        ldb #144
        mul
        addd #vehicle_save
        ldu owner
        leau d,u
        rts
restore_sprites
        jsr get_old
        lbeq restore_done
        clr index
restore_car
        lda index
        ldb #3
        mul
        ldu owner
        leau d,u
        ldd old_cars,u
        lsrb
        jsr map_row
        lda index
        ldb #144
        mul
        addd #vehicle_save
        ldu owner
        leau d,u
        include "restore_car.inc"
        inc index
        lda index
        cmpa #6
        lblo restore_car
restore_done
        rts
draw_sprites
        clr index
draw_car
        jsr sprite_address
        pshs u
        lda pose
        lsla
        ldb car_x
        andb #1
        pshs b
        adda ,s+
        tst index
        beq blue_pose
        adda #8
blue_pose
        pshs a
        lsra
        lsra
        adda #$28
        sta MMU+6
        puls a
        anda #3
        lsla
        lsla
        lsla
        adda #$c0
        clrb
        tfr d,y
        puls u
        jsr ,y
        inc index
        lda index
        cmpa #6
        blo draw_car
        rts
erase_hud
        jsr get_old
        beq erase_done
        ldx owner
        tst old_mode,x
        bne restore_panel
        lda #1
        jsr hud_dynamic
        jmp restore_static_hud
erase_done
        rts

; Solid mode restores all 48 x 224 bytes from canonical terrain, with no
; 10,752-byte save allocation per owner. Cars never overlap this panel.
restore_panel
        lda #1
        sta width
        bra panel
fill_panel
        clr width
panel
        clr scan
panel_row
        lda scan
        adda base_y
        ldb base_x
        addb #112
        jsr map_row
        tst width
        lbeq panel_black
        ldd 0,u
        std 0,x
        ldd 2,u
        std 2,x
        ldd 4,u
        std 4,x
        ldd 6,u
        std 6,x
        ldd 8,u
        std 8,x
        ldd 10,u
        std 10,x
        ldd 12,u
        std 12,x
        ldd 14,u
        std 14,x
        ldd 16,u
        std 16,x
        ldd 18,u
        std 18,x
        ldd 20,u
        std 20,x
        ldd 22,u
        std 22,x
        ldd 24,u
        std 24,x
        ldd 26,u
        std 26,x
        ldd 28,u
        std 28,x
        ldd 30,u
        std 30,x
        ldd 32,u
        std 32,x
        ldd 34,u
        std 34,x
        ldd 36,u
        std 36,x
        ldd 38,u
        std 38,x
        ldd 40,u
        std 40,x
        ldd 42,u
        std 42,x
        ldd 44,u
        std 44,x
        ldd 46,u
        std 46,x
        bra panel_row_done
panel_black
        ldd #0
        std 0,x
        std 2,x
        std 4,x
        std 6,x
        std 8,x
        std 10,x
        std 12,x
        std 14,x
        std 16,x
        std 18,x
        std 20,x
        std 22,x
        std 24,x
        std 26,x
        std 28,x
        std 30,x
        std 32,x
        std 34,x
        std 36,x
        std 38,x
        std 40,x
        std 42,x
        std 44,x
        std 46,x
panel_row_done
        inc scan
        lda scan
        cmpa #224
        lblo panel_row
        rts

; Only occupied static HUD bytes have save-under storage in sparse mode.
draw_static_hud
        lda #$2c
        sta MMU+6
        jmp $c000
restore_static_hud
        lda #$2d
        sta MMU+6
        jmp $c000

; Resolve the first row and the save area for a generated HUD band.
hud_address
        adda base_y
        ldb base_x
        addb #112
        jsr map_row
        ldu owner
        rts

; Save six car dots after the fuel strip. Draw player last, undo in
; reverse order so two cars sharing a cell restore the original terrain.
hud_dynamic
        sta width
        bne dynamics_saved
        jsr get_new
dynamics_saved
        lda base_y
        adda #hud_fuel_y
        ldb base_x
        addb #hud_fuel_x
        jsr map_row
        ldu owner
        leau dynamic_save,u
        clrb
fuel_byte
        tst width
        bne fuel_restore
        lda b,x
        sta ,u+
        pshs b
        lda base_t
        lsra
        lsra
        lsra
        anda #$0f
        adda ,s+
        cmpa #22
        blo fuel_lit
        lda #$ff
        bra fuel_color
fuel_lit
        lda #$33
fuel_color
        sta b,x
        bra fuel_next
fuel_restore
        lda ,u+
        sta b,x
fuel_next
        incb
        cmpb #22
        blo fuel_byte
        tst width
        bne radar_restore
        lda #15
        sta index
radar_draw
        ldx #car_state
        ldb index
        leax b,x
        ldd ,x
        ldx #radar_cells+128
        eora #$80
        eorb #$80
        lda a,x
        ldb b,x
        lsla
        adda #hud_radar_y+radar_crop_y
        addb #hud_radar_x+radar_crop_x
        adda base_y
        addb base_x
        std ,u++
        pshs u
        jsr map_row
        puls u
        lda ,x
        ldb 256,x
        std ,u++
        lda #$bb
        tst index
        bne radar_plot
        lda #$11
        tst radar_flash
        beq radar_plot
        ldb sim_field
        bitb #8
        beq radar_plot
        clra
radar_plot
        sta ,x
        sta 256,x
        lda index
        suba #3
        sta index
        bpl radar_draw
        rts
radar_restore
        leau 24,u
        lda #6
        sta index
radar_undo
        leau -4,u
        ldd ,u
        pshs u
        jsr map_row
        puls u
        ldd 2,u
        sta ,x
        stb 256,x
        dec index
        bne radar_undo
        rts

keyboard_init
        lda $ff01
        anda #$fb
        sta $ff01
        clr $ff00
        ora #4
        sta $ff01
        lda $ff03
        anda #$fb
        sta $ff03
        ldb #$ff
        stb $ff02
        ora #4
        sta $ff03
        stb $ff02
        rts
input
        clr keys
        ldx #key_matrix
input_key
        lda ,x+
        sta $ff02
        lda $ff00
        anda ,x+
        bne key_up
        lda ,x
        ora keys
        sta keys
key_up
        leax 1,x
        cmpx #key_matrix_end
        blo input_key
        lda #$ff
        sta $ff02
        lda keys
        eora held
        anda keys
        sta pressed
        ldb keys
        stb held
        bita #$10
        beq toggle_border
        ldb manual
        eorb #1
        stb manual
toggle_border
        bita #$20
        beq steer
        ldb profiler
        eorb #1
        stb profiler
steer
        lda pressed
        bita #$80
        beq test_panel
        ldb radar_flash
        eorb #1
        stb radar_flash
test_panel
        bita #$40
        beq input_done
        lda hud_mode
        eora #1
        sta hud_mode
input_done
        rts

; Interrupt counter counts actual video fields while rendering and waiting.
; Phase uses an integer word plus an 8-bit fraction: +$0220 per field.
simulation
        lda fields
        tfr a,b
        suba sim_field
        lbeq simulation_done
        sta elapsed
        stb sim_field
sim_tick
        lda fraction
        adda #$20
        sta fraction
        ldd phase
        adcb #2
        adca #0
        cmpd #ROUTE_LEN
        blo global_phase_ok
        subd #ROUTE_LEN
global_phase_ok
        std phase
        tst manual
        beq player_forward
        lda keys
        anda #15
        beq sim_next
        sta request
        ; At each exact road coordinate, accept only the two safe loop
        ; tangents. Reverse pose comes from the preceding segment.
        ldd player_phase
        jsr route_pointer
        lda 2,x
        ldx #direction_bits
        lda a,x
        bita request
        bne player_forward
        ldd player_phase
        subd #1
        bpl previous_phase_ok
        addd #ROUTE_LEN
previous_phase_ok
        jsr route_pointer
        lda 2,x
        eora #2
        ldx #direction_bits
        lda a,x
        bita request
        beq sim_next
        lda #1
        sta reverse
        ldd player_phase
        subd #2
        std player_phase
        lda player_fraction
        suba #$20
        sta player_fraction
        bcc player_reverse_ok
        ldd player_phase
        subd #1
        std player_phase
player_reverse_ok
        ldd player_phase
        bpl sim_next
        addd #ROUTE_LEN
        std player_phase
        bra sim_next
player_forward
        clr reverse
        lda player_fraction
        adda #$20
        sta player_fraction
        ldd player_phase
        adcb #2
        adca #0
        cmpd #ROUTE_LEN
        blo player_phase_ok
        subd #ROUTE_LEN
player_phase_ok
        std player_phase
sim_next
        dec elapsed
        lbne sim_tick
        jsr update_cars
simulation_done
        rts
route_pointer
        pshs d
        lslb
        rola
        addd ,s++
        ldx #route_data
        leax d,x
        rts

direction_bits
        fcb 2,8,1,4
update_cars
        clr index
        ldd phase
        std save_ptr
update_car
        ldd save_ptr
        tst index
        bne rival_phase
        ldd player_phase
rival_phase
        jsr route_pointer
        lda index
        ldb #3
        mul
        ldu #car_state
        leau d,u
        ldd ,x
        std ,u
        lda 2,x
        sta 2,u
        tst index
        bne pose_committed
        tst reverse
        beq pose_committed
        ldd player_phase
        subd #1
        bpl reverse_pose_ok
        addd #ROUTE_LEN
reverse_pose_ok
        jsr route_pointer
        lda 2,x
        eora #2
        sta 2,u
pose_committed
        ldd save_ptr
        addd #88
        cmpd #ROUTE_LEN
        blo car_phase_ok
        subd #ROUTE_LEN
car_phase_ok
        std save_ptr
        inc index
        lda index
        cmpa #6
        blo update_car
        lda car_state+1
        suba #80
        bcc cam_x_positive
        clra
cam_x_positive
        cmpa #24
        bls cam_x_limit
        lda #24
cam_x_limit
        lsra
        anda #$fe
        sta camera_x
        lda car_state
        suba #100
        bcc cam_y_positive
        clra
cam_y_positive
        cmpa #24
        bls cam_y_limit
        lda #24
cam_y_limit
        sta camera_y
        rts
key_matrix
        fcb $df,$08,1,$fd,$01,1 ; Left/A
        fcb $bf,$08,2,$ef,$01,2 ; Right/D
        fcb $f7,$08,4,$7f,$04,4 ; Up/W
        fcb $ef,$08,8,$f7,$04,8 ; Down/S
        fcb $7f,$08,$10,$fb,$01,$20 ; Space/B
        fcb $bf,$01,$80 ; F: row 0, column 6
        fcb $fe,$02,$40 ; H: row 1, column 0
key_matrix_end

        include "route.inc"
radar_cells
        includebin "radar_cells.bin"
demo_palette
        includebin "palette.bin"
runtime_end
        org $c000
        fcb 0
overlay_end
        endc
