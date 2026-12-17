        ; Replace all nine tile IDs for (17,32) in the canonical map.
        lda #49
        sta MMU+2
        ldx #$4000+32*128+51
        ldd #road_id*257
        std ,x
        sta 2,x
        std 128,x
        sta 130,x
        std 256,x
        sta 258,x
cap_repaint
        ; World Y=768 starts exactly on a page boundary. Restore the
        ; hidden owner's two alignments and its mirrored tail only.
        lda parity
        bne cap_odd
        lda #8
        ldx #$4000+212
        bsr cap_clear
        ifndef PICKUP
        lda #24
        endc
        ldx #$4000+211
        ifndef PICKUP
        bsr cap_clear
        endc
        lda #40
        bra cap_last
cap_odd
        lda #32
        ldx #$4000+211
        bsr cap_clear
        ifndef PICKUP
        lda #0
        endc
        ldx #$4000+212
        ifndef PICKUP
        bsr cap_clear
        endc
        lda #16
cap_last
        bsr cap_clear
        dec cap_pending
cap_done
        rts
cap_clear
        sta MMU+2
        ldd #$8888
        std 9*256+4,x
        std 10*256+4,x
        std 11*256+4,x
        std 11*256+6,x
        std 12*256+4,x
        std 12*256+6,x
        std 13*256+4,x
        std 13*256+6,x
        std 14*256+4,x
        std 15*256+4,x
        std 16*256+4,x
        std 17*256+4,x
        std 18*256+3,x
        std 19*256+3,x
        rts
