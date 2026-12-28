; A = tile row, B = tile column. Return X in the $8000 tile aperture.
; Carry set means outside the map. Y, U and DP are preserved.
; Presentation never executes out of a remapped framebuffer aperture.
disk_game_return
        lda #DISK_CARS_3
        sta MMU+6
        jsr $c003+DISK_PRESENTATION
        jmp disk_game_restart

disk_tile_address
        cmpb #DISK_TILE_PITCH
        bhs disk_tile_outside
        cmpa #2*DISK_TILE_SPLIT
        bhs disk_tile_outside
        pshs b
        ldb #DISK_TILE_FIRST
        cmpa #DISK_TILE_SPLIT
        blo disk_tile_page
        suba #DISK_TILE_SPLIT
        incb
disk_tile_page
        stb MMU+4
        ldb #DISK_TILE_PITCH
        mul
        addb ,s+
        adca #$80
        tfr d,x
        andcc #$fe
        rts
disk_tile_outside
        orcc #1
        rts

; Stage one column in low RAM so the terrain painter can remap MMU4.
disk_stage_column
        ldy #$0200
        ldb rows_left
        beq disk_empty_column
        clra
        leau d,y
        pshs u
        lda ty
        ldb strip_pos
        jsr disk_tile_address
        bcs disk_column_zero
        lda ty
disk_column_read
        ldb ,x
        stb ,y+
        cmpy ,s
        beq disk_column_staged
        inca
        leax DISK_TILE_PITCH,x
        cmpa #DISK_TILE_SPLIT
        beq disk_column_switch
        cmpa #2*DISK_TILE_SPLIT
        blo disk_column_read
disk_column_zero
        clr ,y+
        cmpy ,s
        blo disk_column_zero
        bra disk_column_staged
disk_column_switch
        ldb #DISK_TILE_SECOND
        stb MMU+4
        ldb strip_pos
        ldx #$8000
        abx
        bra disk_column_read
disk_column_staged
        leas 2,s
disk_empty_column
        rts

; Stage spans that need zero extension or whose tile aperture will be
; remapped to a terrain mirror. Leave a complete ID list at Y.
disk_span_source
        ldy #$0200
        lda span_len
        bcs disk_span_blank
        ldb #DISK_TILE_PITCH
        subb tx
        cmpb span_len
        blo disk_span_partial
        ldb physical
        cmpb #29
        blo disk_span_copy
        tfr x,y
        rts
disk_span_partial
        pshs b
        suba ,s+
        pshs a
        tfr b,a
        bra disk_span_stage
disk_span_copy
        clr ,-s
disk_span_stage
        tsta
        beq disk_span_pad
disk_span_next
        ldb ,x+
        stb ,y+
        deca
        bne disk_span_next
disk_span_pad
        puls a
        tsta
        beq disk_span_ready
disk_span_blank
        clr ,y+
        deca
        bne disk_span_blank
disk_span_ready
        ldy #$0200
        rts

; The patch list contains [page, dictionary byte count, dictionary, indexes].
; Entries in the dictionary are [big-endian offset delta, XOR mask]. Each
; three-byte group contains four six-bit indexes, with 63 ending the block.
disk_hud_cold
        lda hud_mode
        cmpa disk_hud_theme
        beq disk_hud_reseed
        sta disk_hud_theme
        lda #DISK_CARS_3
        sta MMU+6
        ldy #$c000+DISK_PATCHES
disk_patch_page
        lda ,y+
        beq disk_hud_reseed
        sta MMU+2
        ldb ,y+
        tfr y,u
        leay b,y
        ldx #$4000
disk_patch_group
        ldd ,y++
        pshs d
        lda ,y+
        sta ,-s
        lda #4
        sta ,-s
disk_patch_index
        clra
        ldb #6
disk_patch_shift
        asl 1,s
        rol 3,s
        rol 2,s
        rola
        decb
        bne disk_patch_shift
        cmpa #63
        beq disk_patch_next
        ldb #3
        mul
        pshs u
        leau d,u
        ldd ,u
        leax d,x
        lda 2,u
        eora ,x
        sta ,x
        puls u
        dec ,s
        bne disk_patch_index
        leas 4,s
        bra disk_patch_group
disk_patch_next
        leas 4,s
        bra disk_patch_page
disk_hud_reseed
        lda #DISK_HUD
        sta MMU+6
        jmp $c00c

disk_hud_theme
        fcb 1                   ; payload is the Dark theme
