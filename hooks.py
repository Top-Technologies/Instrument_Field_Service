def pre_init_hook(env):
    # Installing Field Service onto an existing database may encounter the old menu.
    env.cr.execute("""
        UPDATE ir_model_data
           SET module = 'instrument_field_service'
         WHERE module = 'wb_maintenance_integration'
           AND name = 'menu_maintenance_payment_request'
           AND model = 'ir.ui.menu'
           AND NOT EXISTS (SELECT 1 FROM ir_model_data other
                            WHERE other.module = 'instrument_field_service'
                              AND other.name = 'menu_maintenance_payment_request')
    """)
