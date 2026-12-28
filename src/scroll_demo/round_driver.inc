; Fixed RAM shared between the renderer and the round logic page.
score       equ $0300
lives       equ $0306
round_no    equ $0307
fuel        equ $0308
flags_left  equ $0309
game_event  equ $030a
game_state  equ $030b
game_delay  equ $030c
game_grace  equ $030d
game_speed  equ $030e
rival_x     equ $0320
rival_y     equ $0322
rival_dir   equ $0324
rival_stun  equ $0325
smoke_x     equ $0330
smoke_y     equ $0331
smoke_time  equ $0332
fuel_offset equ $0333
game_dirty  equ $0334
game_patch  equ $0335
game_cold   equ $0337
game_slow   equ $0338
game_smokes equ $0339
game_next   equ $033a
game_flash  equ $033c
game_flags  equ $0360
direction_bits
        fcb 2,8,1,4
player_reset
        ldd #15*256+50
        std cell_x
        ldd #15*24+4
        std world_x
        ldd #50*24+4
        std world_y
        lda #3
        sta heading
        lda #4
        sta request
        lda #1
        sta manual
        clr progress
        clr player_fraction
        rts
simulation
        clr game_event
        lda fields
        tfr a,b
        suba sim_field
        stb sim_field
        tsta
        beq update_cars
        cmpa #4
        bls game_elapsed
        lda #2
game_elapsed
        sta elapsed
game_sim_tick
        lda game_state
        cmpa #1
        bne game_dispatch
        jsr drive_player
game_dispatch
        lda #54
        sta MMU+6
        lda #51
        sta MMU+2
        jsr game_tick
        clr pressed
        dec elapsed
        bne game_sim_tick
update_cars
        lda #54
        sta MMU+6
        jsr project_cars
        tst game_cold
        beq game_projected
        ; Teleport only between lives or rounds. Suppress the display
        ; during reseeding, then start the next life with a fresh clock.
        clr game_cold
        ifdef PHASE4
        jsr p4_clear_effects
        endc
        ldx #history
round_invalidate
        clr ,x+
        cmpx #history+12
        blo round_invalidate
        ldx #PALETTE
round_black
        clr ,x+
        cmpx #PALETTE+16
        blo round_black
        jsr choose_surface
        clr $b003
        jsr stream_edges
        jsr choose_surface
        clr $b003
        jsr stream_edges
        ifdef PHASE4_DISK
        jsr disk_hud_cold
        else
        ifdef PHASE4
        jsr p4_hud_clone
        else
        jsr wait_fresh_blank
        endc
        endc
        jsr flip_video
        ldx #demo_palette
        ldy #PALETTE
round_colors
        ldd ,x++
        std ,y++
        cmpy #PALETTE+16
        blo round_colors
        lda fields
        sta sim_field
game_projected
        ifdef PHASE4
        clr p4_busy
        endc
        rts
