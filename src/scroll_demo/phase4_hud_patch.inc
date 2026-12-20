; Relocated to $0180 before ROM reads; dictionary indices select patches.
p4_light_template
        lda #61
        sta MMU+2
        ldd ,x++
        std $0154
        ldb ,x+
        tfr x,u
        lslb
        lslb
        abx
        ldy #$4000
p4_text_patch
        ldb ,x+
        clra
        lslb
        rola
        lslb
        rola
        pshs u
        leau d,u
        ldd ,u
        leay d,y
        ldd 2,u
        sta $ffdf
        sta ,y
        stb 1,y
        sta $ffde
        puls u
        ldd $0154
        subd #1
        std $0154
        bne p4_text_patch
        sta $ffdf
        rts
p4_light_template_end
