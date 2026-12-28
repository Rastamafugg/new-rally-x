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

LOADING_PAGE equ $00
LOADING_RT_PAGE equ $3b
LOADING_COUNT equ $0100
LOADER_RAM equ $0180
PICKUP_HUD_PAGE equ $36
        ifdef PHASE4
RUNTIME_ROM equ $0200
        else
RUNTIME_ROM equ $0200
        endc
        ifdef PHASE4_DISK
        include "disk_layout.inc"
        include "disk_audio_layout.inc"
        include "disk_presentation_layout.inc"
        include "disk_text_save.inc"
        ifgt DISK_TEXT_SAVE_END-($a000+DISK_VECTORS)
        error "Owner 1 text save overlaps fixed interrupt code"
        endc
        else
        include "loading.inc"
        endc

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
        ; Select native RGB with every pen black until the bitmap is ready.
        clr BORDER
        clr $ff9c
        ldx #PALETTE
boot_black
        clr ,x+
        cmpx #PALETTE+16
        blo boot_black
        ldd #$801a              ; 256x192, 16 colors, 128 bytes per line
        std VMODE
        ldd #LOADING_PAGE*$0400
        std VOFF
        clr HOFF
        lda #VBORD
        sta GIRQ
        leay loading_table,pcr
boot_ls_page
        lda ,y+
        sta MMU+2
        ldx ,y++
        ldu #$4000
        lbsr unpack_rle
        cmpy #loading_table_end
        blo boot_ls_page
        lda GIRQ
boot_blank
        lda GIRQ
        bita #VBORD
        beq boot_blank
        leax loading_palette,pcr
        ldy #PALETTE
boot_palette
        ldd ,x++
        std ,y++
        cmpy #PALETTE+16
        blo boot_palette
loading_visible
        ldx #$c000+RUNTIME_ROM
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
        ldu #LOADER_RAM
boot_loader
        lda ,x+
        sta ,u+
        cmpx #loader_end
        blo boot_loader
        jmp LOADER_RAM+loader_entry-loader

loading_palette
        includebin "palette.bin"
        include "loading_boot.inc"

; The progress writer stays below the tile staging area at $0200.
; A selects its physical page, B is the number of slots to show.
loader
        pshs b,y
        sta MMU+2
loading_advance
        ldb LOADING_COUNT
        cmpb ,s
        bhs loading_advanced
        inc LOADING_COUNT
        lslb
        lslb
        ldu #$4000+LOADING_BAR_OFFSET
        leau b,u
        leax loading_glyph,pcr
        ldb #8
loading_progress_row
        ldy ,x++
        sty ,u
        ldy ,x++
        sty 2,u
        leau 128,u
        decb
        bne loading_progress_row
        bra loading_advance
loading_advanced
        puls b,y,pc
loading_glyph
        includebin "loading_glyph.bin"
        ifgt LOADER_RAM+*-loader-$0200
        error "Loading progress writer overlaps tile staging"
        endc

; The relocated loader can switch cartridge banks without unmapping itself.
loader_entry
        clr LOADING_COUNT
        leay stream_table,pcr
boot_page
        lda ,y+
        sta BANK
        lda ,y+
        sta MMU+2
        ldx ,y++
        ldu #$4000
        bsr unpack_rle
        lda #LOADING_PAGE+1
        ldb ,y+
        jsr LOADER_RAM
        cmpy #LOADER_RAM+stream_table_end-loader
        blo boot_page
        clr BANK
        lda #$2f
        sta MMU+6
        sta $ffdf               ; TY=1, all RAM
        jmp $2000

; This is called in ROM for the bitmap and in RAM for the banked streams.
unpack_rle
        ldb ,x+
        bmi unpack_repeat
        incb
unpack_literal_byte
        lda ,x+
        sta ,u+
        decb
        bne unpack_literal_byte
        bra unpack_packet_done
unpack_repeat
        ifdef PHASE4
        cmpb #$fd
        beq unpack_short_copy
        cmpb #$fe
        beq unpack_fast_repeat
        endc
        cmpb #$ff
        beq unpack_full_run
        andb #$7f
        incb
        lda ,x+
unpack_repeat_byte
        sta ,u+
        decb
        bne unpack_repeat_byte
unpack_packet_done
        cmpu #$6000
        blo unpack_rle
        rts
unpack_full_run
        ifdef PHASE4
        ; FF, count, signed displacement. Page-local LZ copies can overlap.
        ldb ,x+
        pshs b,y
        ldd ,x++
        leay d,u
unpack_lz_byte
        lda ,y+
        sta ,u+
        dec ,s
        bne unpack_lz_byte
        leas 1,s
        puls y
        bra unpack_packet_done
unpack_short_copy
        ldd ,x++
        pshs a,y
        anda #$1f
        ora #$e0
        leay d,u
        ldb ,s
        lsrb
        lsrb
        lsrb
        lsrb
        lsrb
        addb #4
        stb ,s
        bra unpack_lz_byte

unpack_fast_repeat
        ; Reserve FF for LZ while keeping long zero padding cheap at boot.
        lda ,x+
        pshs x,y
        ldb #21
        pshs b
        tfr a,b
        tfr d,x
        tfr d,y
        leau 127,u
unpack_fast_block
        pshu d,x,y
        dec ,s
        bne unpack_fast_block
        pshu a
        leau 127,u
        leas 1,s
        puls x,y
        bra unpack_packet_done
        else
        ; Three six-byte stores per iteration cover 126 of the 128 bytes.
        lda ,x+
        pshs x,y
        ldb #7
        pshs b
        tfr a,b
        tfr d,x
        tfr d,y
        leau 128,u
unpack_block
        pshu d,x,y
        pshu d,x,y
        pshu d,x,y
        dec ,s
        bne unpack_block
        pshu d
        leau 128,u
        leas 1,s
        puls x,y
        bra unpack_packet_done
        endc
        include "boot.inc"
stream_table_end
loader_end
        ifgt LOADER_RAM+loader_end-loader-$0400
        error "Relocated loader overlaps owner state"
        endc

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
        ifdef PHASE4_DISK
fields equ disk_irq_fields
        else
fields equ $21
        endc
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
        ifdef PHASE4_DISK
        clra
        tfr a,dp
        clr INIT1
        lda #$6c
        sta INIT0
        sta $ffd9
        clr GIRQ
        clr GFIRQ
        clr BORDER
        clr $ff9c
        ldx #PALETTE
disk_black
        clr ,x+
        cmpx #PALETTE+16
        blo disk_black
        ldd #$807e
        std VMODE
        clr HOFF
        lda #DISK_CARS_3
        sta MMU+6
        jsr $c000+DISK_PRESENTATION
        else
        ifdef PHASE4
        lda #46
p4_copy_sprite_tail
        sta MMU+2
        tfr a,b
        addb #16
        stb MMU+3
        ldx #$4000
        ldu #$6000
p4_copy_sprite_word
        ldy ,x++
        sty ,u++
        cmpx #$5000
        blo p4_copy_sprite_word
        inca
        cmpa #48
        blo p4_copy_sprite_tail
        endc
        endc
disk_game_restart
        ldx #0
clear_dp
        clr ,x+
        cmpx #$100
        blo clear_dp
        inc radar_flash
        ifdef PHASE4
        inc hud_mode           ; Dark is the boot theme.
        ifdef PHASE4_DISK
        lda pres_theme
        eora #1
        sta hud_mode
        endc
        endc
        clr state_a+valid
        clr state_b+valid
        ldd #0
        std phase
        clr fraction
        ifndef PHASE4_DISK
        ; TY=1 makes $3C/$3D writable through the MMU. These three pages
        ; are unused until gameplay, when the two HUD backing pages are reused.
        clra
copy_ls_page
        tfr a,b
        sta MMU+2
        addb #LOADING_RT_PAGE
        stb MMU+3
        ldx #$4000
        ldu #$6000
copy_ls_word
        ldy ,x++
        sty ,u++
        cmpx #$6000
        blo copy_ls_word
        inca
        cmpa #3
        blo copy_ls_page
        jsr loading_blank
        ldd #LOADING_RT_PAGE*$0400
        std VOFF
        endc
        ifdef MAZE
        ifdef ROUND1
        lda #54
        sta MMU+6
        jsr game_setup
        endc
        jsr maze_start
        else
        jsr update_cars
        lda #LEFT_X
        sta camera_x
        lda #TOP_Y
        sta camera_y
        endc
        jsr keyboard_init
        ifdef MAZE
        ; Both owners are cold-filled before enabling the simulation clock.
        inc parity
        jsr choose_surface
        jsr stream_edges
        else
        ldx #state_b
        stx owner
        bsr next_owner
        jsr seed_video
        endc
        ifndef PHASE4_DISK
        lda #LOADING_RT_PAGE+1
        ldb #LOADING_SLOTS-2
        jsr LOADER_RAM
        endc
        ifdef MAZE
        jsr choose_surface
        jsr stream_edges
        else
        bsr next_owner
        jsr seed_video
        endc
        ifndef PHASE4_DISK
        lda #LOADING_RT_PAGE+1
        ldb #LOADING_SLOTS
        jsr LOADER_RAM
        ; The rising PIA field-sync edge is in retrace for both resolutions.
        ; Leave a complete field for the finished bar before changing geometry.
        lda #$36
        sta $ff03
        jsr loading_retrace
        jsr loading_retrace
        jsr loading_retrace
        lda #$7e
        sta VRES
        endc
        jsr flip_video
        ifdef PHASE4_DISK
        jsr disk_hud_cold
        ldx #demo_palette
        ldy #PALETTE
disk_palette
        ldd ,x++
        std ,y++
        cmpy #PALETTE+16
        blo disk_palette
        else
        ifdef PHASE4
        jsr p4_hud_clone
        endc
        endc
gameplay_visible
        ifndef PHASE4_DISK
        ldd #field_irq
        std $010d
        lda #$7e
        sta $010c
        endc
        lda #$34
        sta $ff01
        sta $ff03
        sta $ff21
        sta $ff23
        lda $ff00
        lda $ff20
        ifdef PHASE4_DISK
        lda #aud_off
        sta aud_active
        jsr disk_audio_switch
        lda #2
        sta pres_mode
        endc
        lda #VBORD
        sta GIRQ
        ifdef PHASE4_DISK
        andcc #$af
        else
        andcc #$ef
        endc
        jsr wait_fresh_blank
        bra frame_start

        ifndef PHASE4_DISK
loading_blank
        lda GIRQ
loading_wait
        lda GIRQ
        bita #VBORD
        beq loading_wait
        rts

loading_retrace
        lda $ff02
loading_sync
        tst $ff03
        bpl loading_sync
        rts
        endc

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
        ifndef PHASE4_DISK
field_irq
        lda GIRQ
        bita #VBORD
        beq irq_done
        ifdef MAZE
        inc >fields             ; HUD code temporarily changes DP
        else
        inc fields
        endc
irq_done
        rti
        endc
wait_fresh_blank
        lda fields
wait_blank
        cmpa fields
        beq wait_blank
        rts

frame_start
        ifdef PHASE4_DISK
        lda game_state
        cmpa #4
        lbeq disk_game_return
        endc
        tst profiler
        beq no_profile_start
        lda #$36
        sta BORDER
no_profile_start
        ifdef PHASE4_DISK
        jsr disk_audio_service
        endc
        ifdef MAZE
        jsr input
        ifdef PHASE4_DISK
        tst pres_attract
        beq disk_player_frame
        jsr disk_attract_input
disk_player_frame
        endc
        jsr simulation
        ifdef PICKUP
        jsr pickup_check
        endc
        jsr choose_surface
        else
        jsr next_owner
        jsr input
        jsr simulation
        endc
        inc tick
sprite_restore_start
        ifdef PHASE4
        jsr erase_hud
        endc
        jsr restore_sprites
        ifdef PHASE4
        lda #54
        sta MMU+6
        jsr p4_undo_effects
        endc
hud_erase_start
        ifdef PHASE4
        nop
        endc
        ifndef PHASE4
        jsr erase_hud
        endc
edge_start
        ifdef CAPACITY
        jsr capacity_event
        endc
        ifdef PICKUP
        jsr pickup_commit
        endc
        ifdef ROUND1
        tst game_dirty
        beq skip_repair
        lda #54
        sta MMU+6
        jsr game_repair
skip_repair
        endc
        jsr stream_edges
hud_draw_start
        jsr get_new
        ifdef PHASE4
        lda #54
        sta MMU+6
        jsr p4_draw_effects
car_under_hud_start
        jsr draw_sprites
        endc
        tst hud_mode
        beq sparse_draw
        jsr fill_panel
sparse_draw
        ifdef MAZE
        tst keep_hud
        bne radar_start
        endc
        jsr draw_static_hud
radar_start
        ifdef ROUND1
        lda #55
        ifdef PHASE4
        ifndef PHASE4_DISK
        tst hud_mode
        bne p4_text_dark
        lda #61
p4_text_dark
        endc
        endc
        sta MMU+6
        jsr $c000
        endc
        clra
        jsr hud_dynamic
sprite_draw_start
        ifndef PHASE4
        jsr draw_sprites
        endc
        ldx owner
        ldd camera_x
        std old_x,x
        ifdef MAZE
        lda page
        sta saved_page,x
        ldd bias
        std saved_bias,x
        ldd view_x
        std saved_view,x
        ldd view_y
        std saved_view+2,x
        endc
        lda tick
        sta old_t,x
        lda hud_mode
        sta old_mode,x
        lda #1
        sta valid,x
        clr BORDER
frame_end
        ifdef MAZE
        ; Short frames at the maze boundaries can finish in one field.
        ; Pace them to the same two-field cadence as ordinary movement.
        lda sim_field
        cmpa fields
        bne finish_blank
        jsr wait_blank
finish_blank
        endc
        jsr wait_fresh_blank
flip_start
        jsr flip_video
flip_end
        ifdef ROUND1
        lbra frame_start
        else
        bra frame_start
        endc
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
        ifdef MAZE
        addb voff_bias
        adca #0
        endc
        std VOFF
        lda camera_x
        lsra
        ora #$80
        sta HOFF
        rts
map_row
        ifdef MAZE
        sta map_line           ; B stays intact, no stack spill
        else
        pshs d
        endc
        lsra
        lsra
        lsra
        lsra
        lsra
        ifdef MAZE
        ; U is unused by the maze renderer. Keep MMU 4/5 available.
        else
        adda #SOURCE
        sta MMU+4
        inca
        sta MMU+5
        deca
        suba #SOURCE
        endc
        adda page
        sta MMU+2
        inca
        sta MMU+3
        ifdef MAZE
        lda map_line
        else
        puls d
        anda #$1f
        ora #$80
        tfr d,u
        endc
        anda #$1f
        ora #$40
        ifdef MAZE
        addd bias
        endc
        tfr d,x
        rts
        ifdef MAZE
        include "maze.inc"
        else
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
        endc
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
        ifdef MAZE
        ; The owner aperture is always mapped at $b000 for both passes.
        ; Preserve reverse draw order when removing overlapping cars.
        include "maze_cars.inc"
        else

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
draw_next
        inc index
        lda index
        cmpa #6
        blo draw_car
        rts
        endc
erase_hud
        ifdef MAZE
        clr keep_hud
        endc
        jsr get_old
        beq erase_done
        ldx owner
        ifndef PHASE4
        tst old_mode,x
        bne restore_panel
        endc
        lda #1
        jsr hud_dynamic
        ifdef ROUND1
        lda #55
        sta MMU+6
        jsr $c003
        endc
        ifdef MAZE
        ; Same owner and world origin imply the same alignment, ring
        ; address and terrain. Only the dynamic layer needs replacing.
        ifdef PICKUP
        lda cap_pending
        cmpa #3
        bhs erase_static
        endc
        ifndef PHASE4
        tst hud_mode
        bne erase_static
        else
        tst hud_mode
        beq erase_static
        ldx owner
        lda hud_mode
        cmpa old_mode,x
        bne erase_static
        endc
        ldx owner
        ldd view_x
        cmpd saved_view,x
        bne erase_static
        ldd view_y
        cmpd saved_view+2,x
        bne erase_static
        inc keep_hud
        rts
erase_static
        endc
        ifdef PHASE4
        jsr restore_static_hud
        lda #58
        sta MMU+6
        jmp $c006
        else
        jmp restore_static_hud
        endc
erase_done
        rts

; Solid mode restores all 48 x 224 bytes from canonical terrain, with no
; 10,752-byte save allocation per owner. Cars never overlap this panel.
restore_panel
        ifdef PHASE4
fill_panel
        lda #58
        sta MMU+6
        jmp $c009
        else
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
        ifdef MAZE
        ; 8 KiB plus 4 KiB of each owner's state page, contiguous at $8000.
        lda parity
        adda #60
        sta MMU+4
        lda scan
        ldb #48
        mul
        addd #$8000
        tfr d,u
        tst width
        bne panel_restore_row
        pshs x
        ldb #24
save_black_row
        ldy ,x++
        sty ,u++
        decb
        bne save_black_row
        puls x
        lbra panel_black
panel_restore_row
        else
        tst width
        lbeq panel_black
        endc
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
        endc

; Only occupied static HUD bytes have save-under storage in sparse mode.
draw_static_hud
        ifdef MAZE
        lda #58
        ifdef PHASE4
        ifndef PHASE4_DISK
        tst hud_mode
        bne p4_static_dark
        lda #60
p4_static_dark
        endc
        endc
        ifdef PICKUP
        tst pickup_score
        beq score_ready
        lda #PICKUP_HUD_PAGE
score_ready
        endc
        else
        lda #$2c
        endc
        sta MMU+6
        jmp $c000
restore_static_hud
        ifdef MAZE
        lda #58
        sta MMU+6
        jmp $c003
        else
        lda #$2d
        sta MMU+6
        jmp $c000
        endc

; Resolve the first row and the save area for a generated HUD band.
hud_address
        ifdef MAZE
        ; First band starts at row zero. base_y may cross a page.
        lda base_y
        lsra
        lsra
        lsra
        lsra
        lsra
        adda page
        sta hud_page
        clra
        endc
        adda base_y
        ldb base_x
        addb #112
        ifdef MAZE
        jmp map_row
        else
        jsr map_row
        ldu owner
        rts
        endc

; Save six car dots after the fuel strip. Draw player last, undo in
; reverse order so two cars sharing a cell restore the original terrain.
hud_dynamic
        sta width
        bne dynamics_saved
        ldd camera_x
        std base_x
        lda tick
        sta base_t
dynamics_saved
        lda base_y
        adda #hud_fuel_y
        ldb base_x
        addb #hud_fuel_x
        jsr map_row
        ldu owner
        leau dynamic_save,u
        ifdef MAZE
        tst width
        bne fuel_undo
        ifdef ROUND1
        lda fuel_offset
        ldy #fuel_pattern
        ldb fuel
        cmpb #10
        bhi fuel_standard
        ldy #fuel_warning
fuel_standard
        ifdef PHASE4
        tst hud_mode
        bne p4_fuel_dark
        leay 88,y
p4_fuel_dark
        endc
        else
        lda base_t
        lsra
        lsra
        lsra
        anda #15
        ldy #fuel_pattern
        endc
        leay a,y
        jsr fuel_save
        leau 22,u
        lbra fuel_done
fuel_undo
        jsr fuel_load
        leau 22,u
        lbra radar_restore
fuel_pattern
        fill $33,22
        ifdef ROUND1
        fill $ff,22
fuel_warning
        fill $bb,22
        fill $ff,22
        ifdef PHASE4
        fill $cc,22
        fill $66,22
        fill $bb,22
        fill $66,22
        endc
        else
        fill $ff,15
        endc
        include "fuel.inc"
fuel_done
        else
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
        endc
        ifdef ROUND1
        lda #54
        sta MMU+6
        jmp game_radar
radar_restore
        lda #54
        sta MMU+6
        jmp game_undo
        else
        ifdef LIVE_RADAR
        include "capacity_radar.inc"
        else
        lda #15
        sta index
radar_draw
        ifdef MAZE
        ldx #dot_cells
        ldb index
        ldd b,x
        lsla
        else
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
        endc
        adda #hud_radar_y+radar_crop_y
        addb #hud_radar_x+radar_crop_x
        adda base_y
        addb base_x
        std ,u++
        ifdef MAZE
        jsr map_row
        else
        pshs u
        jsr map_row
        puls u
        endc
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
        ifdef MAZE
        jsr map_row
        else
        pshs u
        jsr map_row
        puls u
        endc
        ldd 2,u
        sta ,x
        stb 256,x
        dec index
        bne radar_undo
        rts
        endc

        endc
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
        ifdef MAZE
        ; Read each keyboard column once, including T on column four.
        include "maze_keys.inc"
        ifdef PHASE4_DISK
        tst pres_control
        beq disk_keyboard_control
        jsr disk_game_joystick
disk_keyboard_control
        jsr disk_audio_credits
        endc
        else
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
        endc
        lda #$ff
        sta $ff02
        lda keys
        eora held
        anda keys
        sta pressed
        ldb keys
        stb held
        ifdef ROUND1
        rts
        else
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
        ifdef PHASE4
        inc game_cold
        endc
input_done
        ifdef MAZE
        ; T is row 2, column 4. The eight shared key flags are occupied.
        lda key_column_four
        coma
        anda #4
        ldb t_held
        sta t_held
        tsta
        beq t_done
        tstb
        bne t_done
        lda step_mode
        eora #1
        sta step_mode
t_done
        endc
        rts

        endc
        ifdef ROUND1
        include "round_driver.inc"
        else
; Interrupt counter counts actual video fields while rendering and waiting.
; Phase uses an integer word plus an 8-bit fraction: +$0220 per field.
simulation
        lda fields
        tfr a,b
        suba sim_field
        lbeq simulation_done
        sta elapsed
        stb sim_field
        ifdef MAZE
        clr player_moved
        endc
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
        ifdef MAZE
        jsr drive_player
        else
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
        endc
sim_next
        dec elapsed
        lbne sim_tick
        jsr update_cars
simulation_done
        rts
        ifndef CAPACITY
route_pointer
        pshs d
        lslb
        rola
        addd ,s++
        ldx #route_data
        leax d,x
        rts
        endc

direction_bits
        fcb 2,8,1,4
update_cars
        ifdef CAPACITY
        jmp project_cars
        else
        ifdef MAZE
        ; Player coordinates come directly from project_cars.
        ldu #car_state+3
        ldd phase
next_route_car
        addd #88
        cmpd #ROUTE_LEN
        blo route_in_range
        subd #ROUTE_LEN
route_in_range
        std save_ptr
        jsr route_pointer
        ldd ,x
        std ,u++
        lda 2,x
        sta ,u+
        ldd save_ptr
        ifndef PICKUP
        cmpu #car_state+18
        blo next_route_car
        endc
        jmp project_cars
        else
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
        endc
        ifndef MAZE
key_matrix
        fcb $df,$08,1,$fd,$01,1 ; Left/A
        fcb $bf,$08,2,$ef,$01,2 ; Right/D
        fcb $f7,$08,4,$7f,$04,4 ; Up/W
        fcb $ef,$08,8,$f7,$04,8 ; Down/S
        fcb $7f,$08,$10,$fb,$01,$20 ; Space/B
        fcb $bf,$01,$80 ; F: row 0, column 6
        fcb $fe,$02,$40 ; H: row 1, column 0
key_matrix_end
        endc

        endc
        ifdef CAPACITY
        include "capacity.asm"
        else
        ifdef PICKUP
        include "pickup.asm"
        endc
        include "route.inc"
radar_cells
        includebin "radar_cells.bin"
        endc
        endc
        ifdef ROUND1
demo_palette
        includebin "palette.bin"
        endc
        ifdef PHASE4
        include "phase4_setup.inc"
        ifndef PHASE4_DISK
        include "light_patch.inc"
; Clone the two HUD code pages after the loading framebuffer is retired.
; Apply sparse literal ROM patches to the cloned HUD and text code.
p4_hud_clone
        lda #PATTERN_BANK
        sta BANK
        sta $ffde
        ldx #PATTERN_PTR
        ldu #$0b00
p4_pattern_load
        ldd ,x++
        std ,u++
        cmpu #$0ea0
        blo p4_pattern_load
        sta $ffdf
        lda #58
        sta MMU+6
        jsr $c00c
        lda #62
        sta MMU+6
        lda #LIGHT_PATCH_BANK
        sta BANK
        sta $ffde
        ldx #LIGHT_PATCH_PTR
        lda #60
        sta MMU+2
        lda ,x+
        sta $0154
        ldy #$4000
p4_hud_patch
        lda ,x+
        pshs a
        anda #31
        beq p4_patch_absolute
        tfr a,b
        clra
        leay d,y
        bra p4_patch_ink
p4_patch_absolute
        ldy ,x++
        leay $4000,y
p4_patch_ink
        puls a
        lsra
        lsra
        lsra
        lsra
        lsra
        ldu #p4_patch_masks
        lda a,u
        sta $ffdf
        sta ,y
        sta $ffde
        dec $0154
        bne p4_hud_patch
        jmp $0180
p4_patch_masks
        fcb 0,6,96,102,12,192,204,0
        endc
        endc
        ifdef PHASE4_DISK
        include "disk_runtime.inc"
        endc
runtime_end
        org $c000
        fcb 0
overlay_end
        ifdef ROUND1
        org $c000
        include "round_game.inc"
game_end
        ifdef PHASE4_DISK
        org $e000+DISK_VECTORS
        include "disk_fixed.inc"
        org DISK_GATEWAYS
        include "disk_audio_gateway.inc"
        endc
        endc
        endc
