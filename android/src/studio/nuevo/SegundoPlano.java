package studio.nuevo;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.PowerManager;
import android.provider.Settings;

import java.util.Locale;

/**
 * Deja que la app siga viva sin abrirla. Sin esto, varias marcas la cierran y la revisión de actualizaciones no corre:
 * primero el permiso de batería de Android y después la pantalla de «inicio automático» propia de la marca.
 */
final class SegundoPlano {
    /** Marca (o parte del nombre), paquete y pantalla de inicio automático. La primera que exista se abre. */
    static final String[][] PANTALLAS = {
        {"xiaomi redmi poco", "com.miui.securitycenter", "com.miui.permcenter.autostart.AutoStartManagementActivity"},
        {"infinix tecno itel", "com.transsion.phonemaster", "com.cyin.himgr.autostart.AutoStartActivity"},
        {"huawei", "com.huawei.systemmanager", "com.huawei.systemmanager.startupmgr.ui.StartupNormalAppListActivity"},
        {"huawei", "com.huawei.systemmanager", "com.huawei.systemmanager.optimize.process.ProtectActivity"},
        {"honor", "com.hihonor.systemmanager", "com.hihonor.systemmanager.startupmgr.ui.StartupNormalAppListActivity"},
        {"oppo realme oneplus", "com.coloros.safecenter", "com.coloros.safecenter.permission.startup.StartupAppListActivity"},
        {"oppo realme oneplus", "com.coloros.safecenter", "com.coloros.safecenter.startupapp.StartupAppListActivity"},
        {"oneplus", "com.oneplus.security", "com.oneplus.security.chainlaunch.view.ChainLaunchAppListActivity"},
        {"vivo iqoo", "com.vivo.permissionmanager", "com.vivo.permissionmanager.activity.BgStartUpManagerActivity"},
        {"asus", "com.asus.mobilemanager", "com.asus.mobilemanager.autostart.AutoStartActivity"},
    };

    private SegundoPlano() { }

    static boolean esDe(String marcas, String fabricante, String marca) {
        for (String m : marcas.split(" ")) {
            if (fabricante.toLowerCase(Locale.ROOT).contains(m) || marca.toLowerCase(Locale.ROOT).contains(m)) return true;
        }
        return false;
    }

    static boolean sinLimites(Context context) {
        PowerManager energia = context.getSystemService(PowerManager.class);
        return energia == null || energia.isIgnoringBatteryOptimizations(context.getPackageName());
    }

    /** Primer toque: el permiso de batería. Ya concedido: la pantalla de la marca o, si no hay, la ficha de la app. */
    static void pedir(Context actividad) {
        Uri app = Uri.parse("package:" + actividad.getPackageName());
        if (!sinLimites(actividad) && abrir(actividad, new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, app))) return;
        for (String[] p : PANTALLAS) {
            if (esDe(p[0], Build.MANUFACTURER, Build.BRAND) && abrir(actividad, new Intent().setComponent(new ComponentName(p[1], p[2])))) return;
        }
        abrir(actividad, new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, app));
    }

    private static boolean abrir(Context actividad, Intent pantalla) {
        try {
            actividad.startActivity(pantalla);
            return true;
        } catch (RuntimeException noEsta) { return false; }   // no existe en este modelo, o la marca no la deja abrir
    }
}
