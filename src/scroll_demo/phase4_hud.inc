; Incremental solid HUD. The terrain streamer repairs exposed left tiles.
        include "phase4_hud_state.inc"
mask_restore
        lda #54
        sta MMU+4
        jmp p4_hud_restore_aux-$4000
mask_fill
        tst >$b4
        lbne mask_done
        lda #54
        sta MMU+4
        jmp p4_hud_fill_aux-$4000
mask_all
        inc mh_full
        lda #112
        sta mh_x
        clr mh_y
        lda #48
        sta mh_w
        lda #225
        sta mh_h
        lbra mask_rect
mask_edges
        tst mh_dy
        bne mask_edges_vertical
        tst mh_align
        lbne mask_done
        tst mh_dx
        lbeq mask_done
        jmp mask_horizontal_pair
mask_edges_vertical
        lda #112
        sta mh_x
        clr mh_y
        lda #225
        sta mh_h
        ldb mh_dx
        beq mask_rows
        bpl mask_right
        negb
        stb mh_w
        bra mask_column
mask_right
        stb mh_w
        lda #160
        suba mh_w
        sta mh_x
        jsr mask_rect
        bra mask_rows
mask_column
        jsr mask_rect
mask_rows
        ldb mh_dy
        lbeq mask_done
        lda #112
        sta mh_x
        lda #48
        sta mh_w
        clr mh_y
        tfr b,a
        tsta
        bpl mask_down
        nega
        sta mh_h
        jsr mask_rect
        lda mh_h
        sta mh_y
        ldx mh_record
        lda 11,x
        nega
        anda #7
        sta mh_h
        bra mask_row_fringe
mask_down
        sta mh_h
        lda #225
        suba mh_h
        sta mh_y
        jsr mask_rect
        ldx mh_record
        lda 11,x
        inca                    ; (old top + 225) modulo 8
        anda #7
        sta mh_h
        lda mh_y
        suba mh_h
        sta mh_y
mask_row_fringe
        tst mh_h
        lbeq mask_done
        lda view_x+1
        lsra
        anda #3
        nega
        adda #4
        sta mh_w
mask_rect
        lda MMU+4
        pshs a
        lda mh_y
        sta mh_row
        lda mh_h
        sta mh_rows
mask_band
        lda #16
        sta mh_chunk
        lda mh_rows
        cmpa mh_chunk
        bhs mask_chunk_ok
        sta mh_chunk
mask_chunk_ok
        lda mh_row
        adda >base_y
        ldb mh_x
        addb >base_x
        jsr >map_row
        cmpx #$6000
        blo mask_address_ready
        leax -$2000,x
        inc MMU+2
        lda MMU+2
        inca
        sta MMU+3
mask_address_ready
        tfr x,d
        anda #$1f
        pshs a
        lda #32
        suba ,s+
        cmpa mh_chunk
        bhs mask_page_chunk
        sta mh_chunk
mask_page_chunk
        clr mh_pattern
        lda MMU+2
        tst mh_align
        beq mask_canonical
        suba #24
mask_canonical
        cmpa #16
        blo mask_ring_page
        suba #16
mask_ring_page
        ; Only the first eight scanlines of page 7 belong to the tail.
        ; Mirroring its later rows can spill into map page 48 at byte carry.
        cmpa #7
        blo mask_tail_ready
        bhi mask_no_mirror
        tfr x,d
        anda #31
        cmpa #8
        bhs mask_no_mirror
        nega
        adda #8
        cmpa mh_chunk
        bhs mask_tail_chunk_ready
        sta mh_chunk
mask_tail_chunk_ready
        lda #7
mask_tail_ready
        inc mh_pattern
        tst mh_align
        beq mask_mirror_page
        adda #24
mask_mirror_page
        sta MMU+2
        inca
        sta MMU+3
mask_no_mirror
        stx mh_dest
mask_repeat_band
        lda mh_w
        cmpa #48
        beq mask_wide_band
        ldx mh_dest
        ldb mh_chunk
        lslb
        ldu #mask_zero_table
        ldu b,u
        clra
        ldb mh_w
        incb
        lsrb
        tfr d,y
        ldd #0
mask_black_pair
        jsr ,u
        leax 2,x
        leay -1,y
        bne mask_black_pair
        bra mask_band_done
mask_wide_band
        lda mh_chunk
        sta mh_col
        ldu mh_dest
        leau 48,u
        ldd #0
        tfr d,x
        tfr d,y
mask_wide_row
        pshu d,x,y
        pshu d,x,y
        pshu d,x,y
        pshu d,x,y
        pshu d,x,y
        pshu d,x,y
        pshu d,x,y
        pshu d,x,y
        leau 304,u
        dec mh_col
        bne mask_wide_row
mask_band_done
        tst mh_pattern
        beq mask_band_advance
        clr mh_pattern
        lda MMU+2
        adda #16
        sta MMU+2
        inca
        sta MMU+3
        lbra mask_repeat_band
mask_band_advance
        lda mh_row
        adda mh_chunk
        sta mh_row
        lda mh_rows
        suba mh_chunk
        sta mh_rows
        lbne mask_band
        puls a
        sta MMU+4
mask_done
        rts
mask_zero_table
        fdb 0,mask_zero_1,mask_zero_2,mask_zero_3,mask_zero_4,mask_zero_5,mask_zero_6,mask_zero_7,mask_zero_8,mask_zero_9,mask_zero_10,mask_zero_11,mask_zero_12,mask_zero_13,mask_zero_14,mask_zero_15,mask_zero_16
mask_zero_16
        std 3840,x
mask_zero_15
        std 3584,x
mask_zero_14
        std 3328,x
mask_zero_13
        std 3072,x
mask_zero_12
        std 2816,x
mask_zero_11
        std 2560,x
mask_zero_10
        std 2304,x
mask_zero_9
        std 2048,x
mask_zero_8
        std 1792,x
mask_zero_7
        std 1536,x
mask_zero_6
        std 1280,x
mask_zero_5
        std 1024,x
mask_zero_4
        std 768,x
mask_zero_3
        std 512,x
mask_zero_2
        std 256,x
mask_zero_1
        std 0,x
        rts

mask_copy
        lda #54
        sta MMU+4
        ifdef PHASE4_DISK
        jmp p4_hud_cold_aux-$4000
        else
        jsr p4_hud_cold_aux-$4000
        lda #58
        ldb #60
        bsr mask_copy_page
        lda #55
        ldb #61
        bsr mask_copy_page
        lda #54
        sta MMU+4
        ldx #p4_light_template-$4000
        ldu #$0180
mask_relocate
        lda ,x+
        sta ,u+
        cmpx #p4_light_template_end-$4000
        blo mask_relocate
        rts
mask_copy_page
        sta MMU+4
        stb MMU+2
        ldx #$4000
        ldu #$8000
mask_copy_word
        ldy ,u++
        sty ,x++
        cmpx #$6000
        blo mask_copy_word
        rts
        endc

; Both alignments have the same byte offset and row phase. Their rings
; differ by eight physical pages. Fill canonical and visible mirror copies
; together; a non-visible mirror aperture aliases its canonical page.
mask_horizontal_pair
        lda MMU+4
        ldb MMU+5
        pshs d
        lda #112
        sta mh_x
        ldb mh_dx
        bpl mask_pair_right
        negb
        incb
        andb #$fe
        bra mask_pair_width
mask_pair_right
        incb
        andb #$fe
        lda #160
        pshs b
        suba ,s+
        sta mh_x
mask_pair_width
        stb mh_w
mask_pair_column
        ; The three apertures map independent copies. At byte $fe the
        ; second word would spill into the next aperture on scanline 31.
        ; Remap the second pair through map_row on the next iteration.
        lda >base_x
        adda >bias+1
        adda mh_x
        cmpa #$fe
        bne mask_pair_normal
        lda #2
        bra mask_pair_step_ok
mask_pair_normal
        lda #4
        cmpa mh_w
        bls mask_pair_step_ok
        lda mh_w
mask_pair_step_ok
        sta mh_col
        clr mh_row
        lda #225
        sta mh_rows
mask_pair_band
        lda mh_row
        adda >base_y
        ldb mh_x
        addb >base_x
        jsr >map_row
        cmpx #$6000
        blo mask_pair_address
        leax -$2000,x
        inc MMU+2
mask_pair_address
        lda MMU+2
        anda #15
        sta MMU+2
        tfr a,b
        addb #8
        andb #15
        clr mh_pattern
        clr mh_tilewidth
        pshs d
        anda #7
        cmpa #7
        bne mask_pair_tail_ready
        tfr x,d
        anda #31
        cmpa #8
        blo mask_pair_tail_chunk
        puls d
        bra mask_pair_two_apt
mask_pair_tail_chunk
        inc mh_tilewidth
mask_pair_tail_ready
        puls d
        cmpa #8
        bhs mask_pair_check_p1
        inc mh_pattern
        adda #16
        sta MMU+3
        addb #24
        stb MMU+4
        bra mask_pair_apt_done
mask_pair_check_p1
        cmpb #8
        bhs mask_pair_two_apt
        inc mh_pattern
        tfr b,a
        adda #24
        sta MMU+3
        adda #16
        sta MMU+4
        bra mask_pair_apt_done
mask_pair_two_apt
        addb #24
        stb MMU+3
mask_pair_apt_done
        tfr x,d
        anda #31
        nega
        adda #32
        cmpa mh_rows
        bls mask_pair_chunk
        lda mh_rows
mask_pair_chunk
        sta mh_chunk
        tst mh_tilewidth
        beq mask_pair_tail_capped
        tfr x,d
        anda #31
        nega
        adda #8
        cmpa mh_chunk
        bhs mask_pair_tail_capped
        sta mh_chunk
mask_pair_tail_capped
        lda mh_chunk
        tfr a,b
        clra
        tfr d,y
        ; D is the black pixel pair. Clear A on both dispatch paths.
        clrb
        lda mh_col
        cmpa #4
        lbeq mask_pair_4
        clra
        tst mh_pattern
        bne mask_pair_2_3
        lbra mask_pair_2_2
mask_pair_2_3
        cmpy #2
        blo mask_pair_2_3_rem
mask_pair_2_3_loop
        std ,x
        std $2000,x
        std $4000,x
        std 256,x
        std $2100,x
        std $4100,x
        leax 512,x
        leay -2,y
        cmpy #2
        bhs mask_pair_2_3_loop
mask_pair_2_3_rem
        leay ,y
        lbeq mask_pair_filled
        std ,x
        std $2000,x
        std $4000,x
        lbra mask_pair_filled
mask_pair_2_2
        cmpy #2
        blo mask_pair_2_2_rem
mask_pair_2_2_loop
        std ,x
        std $2000,x
        std 256,x
        std $2100,x
        leax 512,x
        leay -2,y
        cmpy #2
        bhs mask_pair_2_2_loop
mask_pair_2_2_rem
        leay ,y
        lbeq mask_pair_filled
        std ,x
        std $2000,x
        lbra mask_pair_filled
mask_pair_4
        clra
        tst mh_pattern
        lbeq mask_pair_4_2
        cmpy #2
        blo mask_pair_4_3_rem
mask_pair_4_3_loop
        std ,x
        std 2,x
        std $2000,x
        std $2002,x
        std $4000,x
        std $4002,x
        std 256,x
        std 258,x
        std $2100,x
        std $2102,x
        std $4100,x
        std $4102,x
        leax 512,x
        leay -2,y
        cmpy #2
        bhs mask_pair_4_3_loop
mask_pair_4_3_rem
        leay ,y
        beq mask_pair_filled
        std ,x
        std 2,x
        std $2000,x
        std $2002,x
        std $4000,x
        std $4002,x
        bra mask_pair_filled
mask_pair_4_2
        cmpy #2
        blo mask_pair_4_2_rem
mask_pair_4_2_loop
        std ,x
        std 2,x
        std $2000,x
        std $2002,x
        std 256,x
        std 258,x
        std $2100,x
        std $2102,x
        leax 512,x
        leay -2,y
        cmpy #2
        bhs mask_pair_4_2_loop
mask_pair_4_2_rem
        leay ,y
        beq mask_pair_filled
        std ,x
        std 2,x
        std $2000,x
        std $2002,x
mask_pair_filled
        lda mh_row
        adda mh_chunk
        sta mh_row
        lda mh_rows
        suba mh_chunk
        sta mh_rows
        lbne mask_pair_band
        lda mh_x
        adda mh_col
        sta mh_x
        lda mh_w
        suba mh_col
        sta mh_w
        lbne mask_pair_column
        puls d
        sta MMU+4
        stb MMU+5
        rts
