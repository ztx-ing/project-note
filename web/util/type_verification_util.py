def is_string_array(var):
    return isinstance(var, list) and all(isinstance(item, str) for item in var)