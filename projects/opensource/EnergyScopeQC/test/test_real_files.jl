# Tests on the real ES-QC .dat files. NO parameter value is checked here: users must be free to change
# them (SDR, i_hurdle, per-technology parameters...). Only structural properties are checked. Values are validated
# (a) on the frozen fixtures (test/fixtures) and (b) by the full comparison with AMPL (tests/, Python side).

using EnergyScopeQC.QCFiles

@testset "real files: structure only" begin
    # lists of files declared in Python (shared/utils.py); tests/check_port.py sets these variables
    pw_list, sn_list = get(ENV, "ESQC_PATHWAY_FILES", ""), get(ENV, "ESQC_SNAPSHOT_FILES", "")
    if !isfile(pw_list) || !isfile(sn_list)
        @info "lists of ES-QC files not given (ESQC_PATHWAY_FILES, ESQC_SNAPSHOT_FILES): real-file test skipped"
    else
        pw, sn = read_file_list(pw_list), read_file_list(sn_list)
        # 1. the whole pathway set is readable: no syntax error, no read before definition
        db, dats = new_store(pw); load_dat_files!(db, dats)
        @test !isempty(db.params) && !isempty(db.sets)

        # 2. the snapshot is readable and contains no PES_* file (the two modes are isolated)
        snap, dats = new_store(sn); load_dat_files!(snap, dats)
        @test !isempty(snap.params)
        @test !any(f -> occursin("PES_", basename(f)), values(snap.provenance))

        # 3. no shared state: loading the snapshot twice gives the same result
        snap2, dats2 = new_store(sn); load_dat_files!(snap2, dats2)
        @test snap.params == snap2.params && snap.sets == snap2.sets

        # 4. no parameter mixes keys of different arity
        for (name, d) in db.params
            @test length(unique(length.(keys(d)))) == 1
        end
    end
end
