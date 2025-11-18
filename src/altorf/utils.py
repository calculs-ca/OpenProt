import sys

import re


def slugify(string):

    s = string #str(unicodedata.normalize('NFKD', string).encode('ascii', 'ignore'))

    return re.sub(r'[-\s]+', '-', str(
        re.sub(r'[^\w\s-]', '', s).strip().lower()
    ))


def argzez(start_at):

    l = sys.argv[start_at:]

    z = sys.argv

    try:
        d = dict([
            (l[i], l[i+1])
            for i in range(0, len(l), 2)
        ])

        def get_arg(arg_name, default=None, transform=lambda x:x):
            v = d.get(arg_name)
            if v is None:
                return default

            return transform(v)

        return get_arg
    except IndexError as ex:
        raise Exception("Incorrect number of args: {0}".format(sys.argv))


