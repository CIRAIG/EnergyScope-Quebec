# Writes EVERY parameter of the pathway model as it is loaded (all data files, in loading order): one line per value,
#   name <TAB> index1|index2|... <TAB> value        and, for each parameter, a line  #name <TAB> set1|set2|...  (its declared index sets).
# usage: julia --project=<EnergyScopeQC> dump_allparams.jl <file list> <output tsv>
using EnergyScopeQC.AmplDat, EnergyScopeQC.QCFiles
db = load_pathway_base(read_file_list(ARGS[1]))
open(ARGS[2], "w") do io
    for name in sort(collect(keys(db.params)))
        d = get(db.decls, name, Union{Nothing,String}[])
        println(io, "#", name, "\t", join((x === nothing ? "" : x for x in d), "|"))
        for (k, v) in db.params[name]
            v isa Number || continue
            println(io, name, "\t", join(string.(k), "|"), "\t", repr(Float64(v)))
        end
    end
end
