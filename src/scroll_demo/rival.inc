; One Maze 0 pursuer at Round 1 base speed. Axis priority is a
; deterministic approximation of the arcade intersection policy.
rv_fraction equ $0347
rv_steps equ $0348
rv_cell_x   equ $0326
rv_cell_y   equ $0327
rv_progress equ $0328
rv_smoke_hit equ $0329
rv_exits    equ $032a
rv_want     equ $032b
rv_alt      equ $032c
rv_dx       equ $032d
rv_dy       equ $032e
rv_allow    equ $032f
rv_target_x equ $0340
rv_target_y equ $0341
rv_here_x   equ $0342
rv_here_y   equ $0343
rv_abs_x    equ $0344
rv_abs_y    equ $0345
rv_candidate equ $0346

        ifndef PHASE4
; Known road at row 52, column 15; initially travel north.
rival_reset
        ldd #15*24+4
        std rival_x
        ldd #52*24+4
        std rival_y
        lda #3
        sta rival_dir
        clr rival_stun
        lda #15
        sta rv_cell_x
        lda #52
        sta rv_cell_y
        clr rv_progress
        clr rv_fraction
        rts

; A is 1 only when the player is within 10 pixels on both axes.
rival_tick
        tst rival_stun
        beq rv_contact
        dec rival_stun
        clra
        rts
rv_contact
        ; Caller supplies only a patch overlapping the current road cell.
        tst smoke_time
        beq rv_move
        lda #136
        sta rival_stun
        clra
        rts
rv_move
        lda rv_fraction
        ifdef PHASE4
        adda p4_rspeed+1
        sta rv_fraction
        lda p4_rspeed
        else
        adda #32
        sta rv_fraction
        lda #2
        endc
        adca #0
        sta rv_steps
        ifdef PHASE4
        lbeq rv_safe
        endc
rv_step
        tst rv_progress
        bne rv_pixel
        jsr rv_steer
rv_pixel
        lda rival_dir
        beq rv_right
        cmpa #1
        beq rv_down
        cmpa #2
        beq rv_left
        ldd rival_y
        subd #1
        std rival_y
        bra rv_advanced
rv_right
        ldd rival_x
        addd #1
        std rival_x
        bra rv_advanced
rv_down
        ldd rival_y
        addd #1
        std rival_y
        bra rv_advanced
rv_left
        ldd rival_x
        subd #1
        std rival_x
rv_advanced
        inc rv_progress
        lda rv_progress
        cmpa #24
        bne rv_crash
        clr rv_progress
        lda rival_dir
        beq rv_cell_right
        cmpa #1
        beq rv_cell_down
        cmpa #2
        beq rv_cell_left
        dec rv_cell_y
        bra rv_crash
rv_cell_right
        inc rv_cell_x
        bra rv_crash
rv_cell_down
        inc rv_cell_y
        bra rv_crash
rv_cell_left
        dec rv_cell_x

rv_crash
        dec rv_steps
        lbne rv_step
        ldd world_x
        subd rival_x
        addd #10
        cmpd #21
        bhs rv_safe
        ldd world_y
        subd rival_y
        addd #10
        cmpd #21
        bhs rv_safe
        lda #1
        rts
rv_safe
        clra
        rts

; Prefer the player's larger cell offset, then the other axis. Try both
; opposite signs and current heading before allowing an immediate reverse.
rv_steer
        ifndef PHASE4
        lda cell_x
        sta rv_target_x
        lda cell_y
        sta rv_target_y
        lda progress
        cmpa #12
        blo rv_target_ready
        lda heading
        beq rv_target_right
        cmpa #1
        beq rv_target_down
        cmpa #2
        beq rv_target_left
        dec rv_target_y
        bra rv_target_ready
rv_target_right
        inc rv_target_x
        bra rv_target_ready
rv_target_down
        inc rv_target_y
        bra rv_target_ready
rv_target_left
        dec rv_target_x
rv_target_ready
        endc
        lda rv_cell_y
        ldb #32
        mul
        addb rv_cell_x
        adca #$59
        tfr d,x
        lda ,x
        sta rv_exits
        lda rv_target_x
        suba rv_cell_x
        sta rv_dx
        bpl rv_x_abs
        nega
rv_x_abs
        sta rv_abs_x
        lda rv_target_y
        suba rv_cell_y
        sta rv_dy
        bpl rv_y_abs
        nega
rv_y_abs
        sta rv_abs_y
        lda rv_abs_x
        cmpa rv_abs_y
        blo rv_y_primary
        tst rv_dx
        beq rv_at_target
        bpl rv_x_right
        lda #2
        sta rv_want
        bra rv_x_alt
rv_x_right
        clr rv_want
rv_x_alt
        tst rv_dy
        beq rv_x_no_y
        bpl rv_alt_down
        lda #3
        sta rv_alt
        bra rv_try
rv_alt_down
        lda #1
        sta rv_alt
        bra rv_try
rv_x_no_y
        lda #1
        sta rv_alt
        bra rv_try
rv_y_primary
        tst rv_dy
        bpl rv_y_down
        lda #3
        sta rv_want
        bra rv_y_alt
rv_y_down
        lda #1
        sta rv_want
rv_y_alt
        tst rv_dx
        beq rv_y_no_x
        bpl rv_alt_right
        lda #2
        sta rv_alt
        bra rv_try
rv_alt_right
        clr rv_alt
        bra rv_try
rv_y_no_x
        clr rv_alt
        bra rv_try
rv_at_target
        lda rival_dir
        sta rv_want
        bita #1
        beq rv_target_vertical
        clr rv_alt
        bra rv_try
rv_target_vertical
        lda #1
        sta rv_alt
rv_try
        clr rv_allow
        lda rv_want
        bsr rv_try_dir
        bne rv_steer_done
        lda rv_alt
        bsr rv_try_dir
        bne rv_steer_done
        lda rival_dir
        bsr rv_try_dir
        bne rv_steer_done
        lda rv_alt
        eora #2
        bsr rv_try_dir
        bne rv_steer_done
        lda rv_want
        eora #2
        bsr rv_try_dir
        bne rv_steer_done
        lda #1
        sta rv_allow
        lda rival_dir
        eora #2
        bsr rv_try_dir
rv_steer_done
        rts

; A=heading. Return A=1 when its exit is present and accepted.
rv_try_dir
        sta rv_candidate
        tst rv_allow
        bne rv_test_exit
        ldb rival_dir
        addb #2
        andb #3
        cmpb rv_candidate
        beq rv_bad_exit
rv_test_exit
        ldx #rv_masks
        lda rv_candidate
        lda a,x
        bita rv_exits
        beq rv_bad_exit
        lda rv_candidate
        sta rival_dir
        lda #1
        rts
rv_bad_exit
        clra
        rts

rv_masks
        fcb 2,8,1,4
        endc
