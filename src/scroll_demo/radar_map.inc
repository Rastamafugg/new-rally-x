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
