import csv
import re

class ParsedRow(object):

    row = None

    def get_line_number(self):
        return self.row[22]

    def __str__(self):

        return "{0}(line={1})".format(self.__class__.__name__, self.get_line_number())

class PriceResult(ParsedRow):


    def __init__(self, row, sample_names):

        self.row = row
        self.gene = get_genes(row[0])
        self.id = row[1]
        self.transcript_id = get_transcript(self.id)
        self.location = row[2]
        self.chr = get_chr(self.location)
        self.strand = get_strand(self.location)
        self.segments = get_segments(self.location, self.strand)
        self.nt_orf_len = get_orf_len(self.segments)
        self.candidate_location = row[3]
        self.codon = row[4]
        self.type = row[5]
        self.start = row[6]
        self.range = row[7]
        self.pvalue = row[8]

        samples = []
        for x in range(9, len(row)-1) :
            samples.append([sample_names[x-9], float(row[x])])

        self.sample_readcount = samples
        self.total_readcount = float(row[-1])

def get_transcript(price_id):
    return price_id.split("_")[0]

def get_genes(price_gene_list):
    return list(map(int, price_gene_list.split("_")))


def get_chr(price_loc):
    # 1+:3857383-3857461
    parts = price_loc.split(":")
    # 1+, trim last char
    chr = parts[0].rstrip("+-")
    return chr


def get_strand(price_loc):
    # 1+:3857383-3857461
    p = re.compile('\+:')
    m = p.search(price_loc)
    if m:
        return 1

    p = re.compile('\-\:')
    m = p.search(price_loc)
    if m:
        return -1

    return 0


def get_segments(price_loc, strand):
    # 1+:3857383-3857461
    parts = price_loc.split(":")
    # 1744607-1744668|1745723-1745755
    segs_str = parts[1].split("|")
    segs = []
    for p in segs_str:
        (s, e) = p.split("-")
        segs.append((int(s), int(e) - 1))

    if strand == -1:
        return list(reversed(segs))
    else:
        return segs


def get_orf_len(price_segments):
    # 1744607-1744668|1745723-1745755
    len =0
    for s, e in price_segments:
        len += int(e) - int(s)
    return len

def parse(complete_file_name, stop_at_line_number=None):

    """
    :param complete_file_name:
    :param stop_at_line_number: if None, parses the whole file, if not None, stops parsing line "stop_at_line_number"
    :return: an iterator of ProteinRow
    """

    c = 0

    def read_price_result():
        with open(complete_file_name) as file:
            tsvin = csv.reader(file, delimiter='\t')

            for row in tsvin:
                if stop_at_line_number is not None and c >= stop_at_line_number:
                    break

                yield row
    sample_names= []
    for price_row in read_price_result():
        p = re.compile('Gene')
        m = p.match(price_row[0])
        if m:
            for x in range(9, len(price_row) - 1):
                sample_names.append(price_row[x])
        else:
            yield PriceResult(price_row,sample_names)


def test_parse2():

    c = 0

    for p in parse("/vagrant/tmp/price/FDR_ORF.tsv"):
        print(c, " -- ", p.gene, ",", p.id)
        c += 1
        #if(c == 10):
         #   break

#test_parse2()