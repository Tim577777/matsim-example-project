def get_node_id(lon, lat):
        nonlocal next_node_id
        key = (round(lon, 7), round(lat, 7))
        if key in node_dict:
            return node_dict[key]
        nid = str(next_node_id)
        next_node_id += 1
        node_dict[key] = nid
        node_list.append((nid, lon, lat))
        return nid


