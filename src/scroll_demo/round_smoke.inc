; Three road placement attempts per accepted input. A slot lives for up
; to 240 ticks unless contacted first. The unhit lifetime is provisional.
smoke_tick
        ldx #game_clouds
age_smoke
        tst ,x
        beq age_next
        dec ,x
age_next
        leax 3,x
        cmpx #game_clouds+9
        blo age_smoke
        lda pressed
        bita #16
        beq try_cloud
        tst game_smokes
        bne try_cloud
        jsr awards_smoke
        tsta
        beq try_cloud
        lda #3
        sta game_smokes
        lda #5
        sta game_event
        ldd #$ffff
        std game_next
try_cloud
        tst game_smokes
        beq smoke_done
        ; A cell is behind the player once its midpoint is passed.
        lda progress
        cmpa #12
        blo smoke_done
        ldd cell_x
        cmpd game_next
        beq smoke_done
        std game_next
        dec game_smokes
        ldu #game_flags
        ldy #flag_table
cloud_road
        tst ,u+
        beq cloud_pass
        cmpd ,y
        beq smoke_done
cloud_pass
        leay 33,y
        cmpu #game_flags+10
        blo cloud_road
        ldx #game_clouds
cloud_free
        tst ,x
        beq cloud_store
        leax 3,x
        cmpx #game_clouds+9
        blo cloud_free
        rts
cloud_store
        std 1,x
        lda #240
        sta ,x
smoke_done
        rts

; Present the closest active patch to the rival collision routine.
game_contact
        clr smoke_time
        ldx #game_clouds
cloud_scan
        tst ,x
        beq cloud_skip
        lda 1,x
        ldb #24
        mul
        addd #16
        subd rival_x
        cmpd #24
        bhi cloud_skip
        lda 2,x
        ldb #24
        mul
        addd #16
        subd rival_y
        cmpd #24
        bhi cloud_skip
        ldd 1,x
        std smoke_x
        lda ,x
        sta smoke_time
        bra cloud_found
cloud_skip
        leax 3,x
        cmpx #game_clouds+9
        blo cloud_scan
cloud_found
        pshs x
        lda rival_stun
        pshs a
        jsr rival_tick
        tfr a,b
        puls a,x
        tsta
        bne was_stunned
        tst rival_stun
        beq contact_done
        cmpx #game_clouds+9
        bhs contact_done
        clr ,x
        lda #6
        sta game_event
        bra contact_done
was_stunned
        tst rival_stun
        bne contact_done
        lda #7
        sta game_event
contact_done
        tfr b,a
        rts
