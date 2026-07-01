<#import "template.ftl" as layout>
<@layout.registrationLayout
    displayMessage=false;
    section
>
    <#if section = "header">
        ${msg("linkIdpActionTitle", idpDisplayName)}
    <#elseif section = "form">
        <div id="kc-form">
            <div id="kc-form-wrapper">
                <div id="kc-link-text">
                    ${msg("linkIdpActionMessage", idpDisplayName)}
                </div>
                <form id="kc-link-idp-form" action="${url.loginAction}" method="post">
                    <div id="kc-form-buttons" class="kc-form-actions">
                        <button id="kc-continue" type="submit" name="continue">${msg("doContinue")}</button>
                        <button id="kc-cancel" type="submit" name="cancel-aia">${msg("doCancel")}</button>
                    </div>
                </form>
            </div>
        </div>
    </#if>
</@layout.registrationLayout>
