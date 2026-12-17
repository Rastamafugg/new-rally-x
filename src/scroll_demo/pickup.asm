; One Round 1 object. The two owner buffers always alternate. Both need
; their old overlays removed before clearing the cached flag silhouette.
        include "capacity.inc"
pickup_cell equ $b8             ; zero for road, one for a normal flag
cap_gone equ $b9                ; collected count
cap_pending equ $ba             ; remaining patch passes
pickup_score equ $bb            ; one award only
cap_y equ $bd
cap_x equ $be
cap_dots equ dot_cells

pickup_setup
        inc pickup_cell
        lda #255
        sta car_state+6
        sta car_state+9
        sta car_state+12
        sta car_state+15
        ldd #$0302              ; radar relative to crop (15,29)
        std dot_cells+6
        lda #49
        sta MMU+2
        ldx #$4000+32*128+51
        ldy #pickup_tiles
        ldb #3
pickup_row
        lda ,y+
        sta ,x
        lda ,y+
        sta 1,x
        lda ,y+
        sta 2,x
        leax 128,x
        decb
        bne pickup_row
        rts
pickup_tiles
        includebin "flag.bin"

; A car centre closer than half a cell to the flag on both axes.
; Test after simulation, including a direction change between ticks.
pickup_check
        tst pickup_cell
        beq pickup_done
        ldd world_x
        subd #17*24+4-11
        cmpd #22
        bhi pickup_done
        ldd world_y
        subd #32*24+4-11
        cmpd #22
        bhi pickup_done
        clr pickup_cell
        inc cap_gone
        lda #100
        sta pickup_score
        lda #4
        sta cap_pending
pickup_done
        rts

; The flag is central, away from the prepared edges. Updating the
; canonical map once also covers every later stream after eviction.
pickup_commit
        lda cap_pending
        beq pickup_done
        cmpa #3
        beq cap_repaint
        lblo pickup_primary
        include "flag_clear.inc"
; The shifted scanout wraps through the mirrored tail at pickup.
; Its primary copy cannot enter scanout until view_y reaches 768.
; Even a reversal leaves over 80 pixels before that boundary.
pickup_primary
        tst parity
        bne primary_odd
        lda #24
        ldx #$4000+211
        bra cap_last
primary_odd
        clra
        ldx #$4000+212
        bra cap_last
        include "radar_map.inc"
