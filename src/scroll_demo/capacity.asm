; Synthetic Phase 1 workload, assembled only for maze-capacity.
        include "capacity.inc"
ROUTE_LEN equ 512
cap_options equ $b8             ; bit 0 suppresses pickup, bit 1 suppresses PSG
cap_gone equ $b9
cap_pending equ $ba
cap_bursts equ $bb
cap_first equ $bc
cap_y equ $bd
cap_x equ $be
cap_dots equ $0300              ; 9 triples, separate from ring history
cap_actors equ $e0              ; 7 triples (screen Y, X, pose)
capacity_cars
        ldd dot_cells
        std cap_dots
        ldd #$0302             ; removable flag at cell (17,32)
        std cap_dots+24
        ldx #cap_actors
        ldu #cap_dots+3
        ldy #cap_cell
        lda #12
        ldb phase+1
        negb
cap_actor
        andb #$7e
        addb #17
        std ,x
        lda #2
        sta 2,x
        clra
        addd view_x
        ldb d,y
        subb #15
        stb 1,u
        clra
        ldb ,x
        addd view_y
        lda d,y
        suba #29
        sta ,u
        ldd ,x
        adda #30
        addb #7
        leau 3,u
        leax 3,x
        cmpx #cap_actors+21
        blo cap_actor
        ; Synthetic eligibility change. Slots fill from high to low,
        ; retaining rivals 3-5 when 6 and 7 replace 1 and 2.
        ldx #cap_actors
        lda phase+1
        anda #64
        sta cap_first
        beq cap_select
        leax 15,x
cap_select
        ldd ,x
        std car_state+15
        ldd 3,x
        std car_state+12
        ldd cap_actors+6
        std car_state+9
        ldd cap_actors+9
        std car_state+6
        ldd cap_actors+12
        std car_state+3
        lda #2
        sta car_state+5
        sta car_state+8
        sta car_state+11
        sta car_state+14
        sta car_state+17
        rts

cap_map_dot
        sta map_line
        lsra
        lsra
        lsra
        lsra
        lsra
        adda page
        sta ,u+
        sta MMU+2
        inca
        sta MMU+3
        lda map_line
        anda #31
        ora #$40
        addd bias
        std ,u++
        tfr d,x
        rts

capacity_event
        lda cap_options
        bita #2
        bne cap_no_audio
        ; Exercise the port even on peak turns. Keep output muted.
        ldx #cap_psg
cap_write
        lda ,x+
        sta $ff41
        cmpx #cap_psg_end
        blo cap_write
        inc cap_bursts
cap_no_audio
        tst cap_pending
        bne cap_repaint
        tst cap_gone
        bne cap_done
        lda cap_options
        bita #1
        bne cap_done
        ldd view_x
        cmpd #284
        bne cap_done
        ldd view_y
        cmpd #760
        blo cap_done
        cmpd #768
        bhi cap_done
        inc cap_gone
        lda #2
        sta cap_pending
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
        lda #24
        ldx #$4000+211
        bsr cap_clear
        lda #40
        bra cap_last
cap_odd
        lda #32
        ldx #$4000+211
        bsr cap_clear
        lda #0
        ldx #$4000+212
        bsr cap_clear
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
cap_psg
        fcb $9f,$bf,$df,$ff,$80,$12,$a0,$21
cap_psg_end
cap_cell
        includebin "cell.bin"
