def _prepare_for_bulk_create(instance):
    """
    Prepare a morango SyncableModel instance for bulk_create by manually
    setting the fields that would normally be set during save().
    """
    instance.pre_save()
    instance.id = instance.calculate_uuid()
    instance._morango_dirty_bit = True
