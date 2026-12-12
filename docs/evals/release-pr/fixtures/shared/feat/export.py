def export(records, since=None):
    return [record for record in records if since is None or record["date"] >= since]
