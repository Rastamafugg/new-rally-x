; HUD calls use MMU4 at $8000; internal branches/calls are PC-relative.
; p4_reveal_prepare is called through MMU6 by the terrain streamer.
; Each owner tracks both terrain alignments, independently of car/text saves.
p4_hud_select
        ldx owner
        leax $80,x
        tst mh_align
        beq p4_hud_selected
        leax 16,x
p4_hud_selected
        stx mh_record
        rts
p4_hud_delta
        ldd view_x
        subd 8,x
        asra
        rorb
        stb mh_dx
        cmpd #-47
        blt p4_hud_far
        cmpd #47
        bgt p4_hud_far
        ldd view_y
        subd 10,x
        stb mh_dy
        cmpd #-223
        blt p4_hud_far
        cmpd #223
        ble p4_hud_delta_ready
p4_hud_far
        inc mh_full
p4_hud_delta_ready
        rts
p4_hud_restore_aux
        rts
p4_reveal_prepare
        tst refilled
        lbne p4_reveal_prepared
        tst hud_mode
        lbeq p4_reveal_prepared
        lda parity
        adda #62
        sta MMU+5
        ldx #$b080
        tst align_x
        beq p4_reveal_record
        leax 16,x
p4_reveal_record
        ldd view_x
        andb #$fd
        tst align_x
        beq p4_reveal_phase
        orb #2
p4_reveal_phase
        subd 8,x
        asra
        rorb
        lble p4_reveal_prepared
        stb mh_width_left
        ldd 8,x
        lsra
        rorb
        addd #112
        std mh_wx
p4_reveal_byte
        ldb mh_wx+1
        andb #3
        lda #4
        pshs b
        suba ,s+
        cmpa mh_width_left
        bhi p4_reveal_partial
        ; Full remainder of tile mh_wx>>2 is revealed: use compiled column painter.
        pshs a
        ldd mh_wx
        lsra
        rorb
        lsra
        rorb
        stb strip_pos
        lda #29
        sta rows_left
        clr prefix_len
        jsr p4_reveal_col
        puls a
        sta mh_w
        bra p4_reveal_advance
p4_reveal_partial
        lda mh_width_left
        sta mh_w
        ifdef PHASE4_DISK
        ldd mh_wx
        lsra
        rorb
        lsra
        rorb
        stb strip_pos
        lda target_y
        sta ty
        lda #29
        sta rows_left
        jsr disk_stage_column
        else
        lda target_y
        lsra
        lsra
        lsra
        lsra
        lsra
        lsra
        adda #48
        sta MMU+4
        inca
        sta MMU+5
        ldd mh_wx
        lsra
        rorb
        lsra
        rorb
        pshs b
        lda target_y
        anda #63
        ldb #128
        mul
        adda #$80
        addb ,s+
        tfr d,x
        ldy #$0200
        ldb #128
        lda #29
        sta rows_left
p4_reveal_stage
        lda ,x
        sta ,y+
        abx
        dec rows_left
        bne p4_reveal_stage
        endc
        ldd mh_wx
        addd #8
        subb align_x
        sbca #0
        std left_edge
        lda ring_y
        sta physical
        lda #29
        sta rows_left
        ldy #$0200
        jsr p4_reveal_blit
p4_reveal_advance
        clra
        ldb mh_w
        addd mh_wx
        std mh_wx
        lda mh_width_left
        suba mh_w
        sta mh_width_left
        lbne p4_reveal_byte
p4_reveal_prepared
        rts
p4_hud_fill_aux
        clr mh_align
        ldd view_x
        pshs d
        ldd base_x
        pshs d
        ldd bias
        pshs d
        lda page
        pshs a
p4_hud_fill_next
        clr mh_full
        lbsr p4_hud_select
        lbsr p4_hud_phase
        lbsr p4_hud_context
        lda #1
        sta mh_op
        tst 3,x
        beq p4_hud_fill_all
        lbsr p4_hud_delta
        tst mh_full
        bne p4_hud_fill_all
        jsr $c00f
        bra p4_hud_store_current
p4_hud_fill_all
        jsr $c012
p4_hud_store_current
        ldx mh_record
        lbsr p4_hud_store
        inc mh_align
        lda mh_align
        cmpa #2
        blo p4_hud_fill_next
        puls a
        sta page
        puls d
        std bias
        puls d
        std base_x
        puls d
        std view_x
        rts
p4_hud_phase
        lda view_x+1
        anda #$fd
        tst mh_align
        beq p4_hud_phase_ready
        ora #2
p4_hud_phase_ready
        sta view_x+1
        rts
p4_hud_context
        lda parity
        eora mh_align
        beq p4_hud_context_y
        lda #32
p4_hud_context_y
        adda target_y
        anda #63
        tfr a,b
        lsra
        lsra
        tst mh_align
        beq p4_hud_context_page
        adda #24
p4_hud_context_page
        sta page
        andb #3
        lslb
        lslb
        lslb
        lda view_y+1
        anda #7
        pshs b
        adda ,s+
        sta base_y
        ldd view_x
        lsra
        rorb
        addd #8
        pshs b
        andb #$f8
        std bias
        puls b
        andb #6
        stb base_x
        rts
p4_hud_store
        ldd base_x
        std ,x
        lda hud_mode
        sta 3,x
        sta 4,x
        lda page
        sta 5,x
        ldd bias
        std 6,x
        ldd view_x
        std 8,x
        ldd view_y
        std 10,x
        rts
p4_hud_cold_aux
        jsr get_new
        ldd view_x
        pshs d
        ldd base_x
        pshs d
        ldd bias
        pshs d
        lda parity
        pshs a
        lda page
        pshs a
        lda MMU+5
        sta mh_old5
        clr mh_align
p4_hud_cold_align
        clr mh_owner
p4_hud_cold_owner
        lda mh_owner
        sta parity
        adda #62
        sta MMU+5
        lbsr p4_hud_phase
        lbsr p4_hud_context
        tst hud_mode
        beq p4_hud_cold_store
        lda #1
        sta mh_op
        jsr $c012
p4_hud_cold_store
        ldx #$b080
        tst mh_align
        beq p4_hud_cold_record
        leax 16,x
p4_hud_cold_record
        lbsr p4_hud_store
        inc mh_owner
        lda mh_owner
        cmpa #2
        blo p4_hud_cold_owner
        inc mh_align
        lda mh_align
        cmpa #2
        blo p4_hud_cold_align
        lda mh_old5
        sta MMU+5
        puls a
        sta page
        puls a
        sta parity
        puls d
        std bias
        puls d
        std base_x
        puls d
        std view_x
        clr mh_full
        clr mh_dx
        clr mh_dy
        rts
