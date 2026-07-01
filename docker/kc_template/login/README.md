# Andromeda Keycloak Theme

This theme provides a consistent visual experience for Keycloak login pages that matches the Andromeda design system.

## Deployment

1. Copy the `kc_template/login` directory to Keycloak themes directory (typically `$KEYCLOAK_HOME/themes`)
2. Restart Keycloak to load the new theme
3. In Keycloak realm settings, set the theme to `andromeda`:
   - Go to the realm settings in the Keycloak admin console
   - Navigate to the "Login" tab
   - Set "Theme" to `andromeda`

## Theme Configuration

The theme is configured through the `theme.properties` file:
- `name=andromeda` - The internal name of the theme
- `displayName=Andromeda` - The display name shown in the admin console
- `parent=base` - The parent theme to inherit from


## Updating the Theme
### After Keycloak Upgrade
1. After upgrading Keycloak, test the theme to ensure compatibility
2. If the theme doesn't work, check the Keycloak logs for any errors
3. If needed, reapply the theme configuration in the realm settings

### Customizing the Theme
To customize the theme:
1. Modify the `resources/andromeda.css` file
2. Update the FreeMarker templates in the `login.ftl`, `error.ftl`, and `account-link-confirm.ftl` files
3. Update the `messages.properties` file for custom error messages
4. Rebuild and redeploy the theme
